// A chat's page: its name and the one note beside it, the menu control, the
// rows of its timeline with the owner's sends on their way, and the
// composer, which stops the run while one works. Other areas plug in the
// head's menu, a side panel, a line above the composer, controls in it, and
// what they draw of the chat's items. "Chat", "ChatWorking" and
// "ChatWaiting" are this page in its chat's states. A search hit opens the
// page as the stretch read around the item found, with "Go to the newest";
// a message sent from it shows at the newest, so the page goes there.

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
    /// The row of the waiting question whose answers the page keeps in
    /// view, until the owner scrolls: its card can grow after it first
    /// shows, as its parts are drawn.
    @State private var keptInView: String?

    let panel: ChatPanelPlace?
    /// The item a search found, when the page is the stretch read around it.
    let around: ItemId?

    /// The view lines of the chat and of the chat beside one of its panels.
    /// A new chat, or a new source, gets a page of its own, since its reads
    /// and its acts are another's; opening a panel, or going from a
    /// stretch to the newest, keeps the page.
    static let lines = [
        RouteName.chat, .chatAround, .runDetails, .runStep, .undoPlan, .runChanges,
    ].map { name in
        ViewLine(route: name) { route, parts, context in
            guard let session = chatSession(of: route) else { return AnyView(EmptyView()) }
            let around: ItemId? = if case .chatAround(_, let item) = route { item } else { nil }
            return AnyView(
                ChatView(
                    context: context, parts: parts, session: session,
                    panel: ChatPanelPlace(route), around: around
                )
                .id(ChatPageKey(source: ObjectIdentifier(context.source), session: session)))
        }
    }

    init(
        context: ScreenContext, parts: [PartLine], session: SessionId, panel: ChatPanelPlace?,
        around: ItemId?
    ) {
        self.context = context
        self.parts = parts
        self.panel = panel
        self.around = around
        // Made here rather than when the page appears, so the first frame
        // already draws the chat. A picture's fixture may hold what the
        // owner had typed.
        let typed: String =
            if case .string(let text) = context.local["chat.typed"] { text } else { "" }
        _chat = State(
            initialValue: OpenChat(
                session: session, source: context.source, acts: context.acts, typed: typed))
        // A picture's fixture may also hold the head's menu open, so the
        // menu's entries, which other areas plug in, can be drawn.
        _menuOpen = State(initialValue: context.local["chat.menu_open"] == .bool(true))
        _sentOnScreen = State(initialValue: SentRowsOnScreen(context: context))
    }

    var body: some View {
        content
            .holdingRead(
                Calls.sessionGet, SessionGetParams(session: chat.session),
                in: context.source.loader
            )
            .modifier(StretchRead(session: chat.session, around: around, context: context))
            .task { await chat.timeline.open() }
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
                .environment(\.ground, state.night ? .night : .day)
        }
    }

    private func shown(_ state: ChatState) -> some View {
        ScrollViewReader { proxy in
            page(state, proxy: proxy)
                .onChange(of: state.stretch?.found, initial: true) { _, found in
                    if let found { proxy.scrollTo(found, anchor: .center) }
                }
                // A question that waits closes by itself, so its answers
                // stay in view: the foot of its card at the foot of the
                // chat, when it is there as the chat opens and when it comes
                // while it is open. A card that fits shows from its title
                // too; a taller one keeps its answers, with "Read all of it"
                // above them.
                .onChange(of: state.openQuestion, initial: true) { _, question in
                    guard state.stretch == nil else { return }
                    keptInView = question
                    if let question { proxy.scrollTo(question, anchor: .bottom) }
                }
                // Once the owner scrolls, the page stays where they put it.
                .onScrollPhaseChange { _, phase in
                    if phase == .interacting { keptInView = nil }
                }
                // An older page goes in above the rows the owner was
                // reading, so the page stays on them rather than jumping to
                // the new top, which would ask for the next page at once.
                .onChange(of: state.rows.first?.id) { before, _ in
                    if let before, state.stretch == nil {
                        proxy.scrollTo(before, anchor: .top)
                    }
                }
        }
    }

    private func page(_ state: ChatState, proxy: ScrollViewProxy) -> some View {
        ChatPage {
            ChatTitle(name: state.title)
        } note: {
            if let note = state.note {
                Text(verbatim: note.text)
            }
            PartsHost(kind: .chatHeadNote, plugged: parts, context: context)
        } controls: {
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
        } banner: {
            PartsHost(kind: .chatBand, plugged: parts, context: context)
        } talk: {
            if state.earlier {
                // A new line for each page read, so the next page is asked
                // for only once the owner scrolls up to it again.
                ChatEarlier(older: chat.timeline.older) {
                    Task { await chat.timeline.readOlder() }
                }
                .id(state.rows.first?.id)
            }
            ForEach(state.rows) { row in
                ChatRowView(row: row, session: state.session, chat: chat, context: context)
                    .onScreenWhenSent(row, in: sentOnScreen)
                    .modifier(
                        AnswersKeptInView(
                            row: row.id, keptInView: keptInView, proxy: proxy))
            }
        } above: {
            if state.stretch != nil {
                Button(ChatWords.goToNewest.text, action: goToNewest)
                    .buttonStyle(.canvas(.line, height: .small))
            }
            ChatAbove(chat: chat, zone: context.source.loader.ownerZone)
            PartsHost(kind: .chatAboveComposer, plugged: parts, context: context)
        } composer: {
            ChatComposerView(
                chat: chat, composer: state.composer, maySend: context.acts != nil,
                afterSend: state.stretch == nil ? {} : goToNewest,
                plugged: { PartsHost(kind: .chatComposer, plugged: parts, context: context) }
            )
            .overlay(alignment: .topLeading) {
                PartsHost(kind: .chatComposerList, plugged: parts, context: context)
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
}

extension ChatView {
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

/// The chat's name: the one the owner gave it, its first words, or the
/// app's own words for a chat with neither.
private struct ChatTitle: View {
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

/// Above the composer: the refusal's message of the last send that saved
/// nothing.
private struct ChatAbove: View {
    let chat: OpenChat
    let zone: DrawingZone
    @Environment(\.ground) private var ground

    var body: some View {
        if let refusal = chat.sends?.refusal {
            MarkedTextView(
                refusal, role: TextRole.note.on(ground), outsideLabel: ShellWords.fromOutside)
        }
        if let again = chat.carryOnHere {
            // The card of an act the chat's own rows started sits at the end
            // of the list, above the composer.
            if let card = again.card {
                ChallengeCardView(
                    card: card, state: again.state, zone: zone,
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
    let maySend: Bool
    /// What follows the owner's send: from a stretch, the newest items.
    let afterSend: () -> Void
    @ViewBuilder let plugged: Plugged

    var body: some View {
        Composer(
            ChatWords.message, prompt: composer.prompt, text: $chat.draft, onReturn: send,
            controls: { plugged },
            send: {
                if let run = composer.stops, !chat.hasDraft {
                    SendButton(.stop, ChatWords.stop, tip: ActWords.stopTip) {
                        Task { await chat.stopRun(run) }
                    }
                    .disabled(chat.stop?.state.isAtAnEnd == false)
                } else {
                    SendButton(.send, ChatWords.send, tip: ActWords.sendTip, action: send)
                        .disabled(!chat.hasDraft)
                }
            }
        )
        .disabled(!maySend)
    }

    private func send() {
        Task { await chat.send() }
        afterSend()
    }
}

/// Brings the foot of the waiting question's card to the foot of the chat
/// again each time the card's height changes, while the page keeps its
/// answers in view. Every row carries it, so a row's views keep who they
/// are, and with them the card's own state, when the page stops keeping
/// it; only the kept row acts.
private struct AnswersKeptInView: ViewModifier {
    let row: String
    let keptInView: String?
    let proxy: ScrollViewProxy

    func body(content: Content) -> some View {
        content.onGeometryChange(for: CGFloat.self) {
            $0.size.height
        } action: { _ in
            if row == keptInView { proxy.scrollTo(row, anchor: .bottom) }
        }
    }
}
