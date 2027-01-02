// The answer over the box at the foot of a page: what the owner asked there,
// and what Lamplighter says and does about it, drawn from the chat's own rows.
// The page stays as it is. "Open as a chat" goes to the chat, and the close
// control puts the answer away, which leaves the chat in the list.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The newest question and answer of a chat, over the box they were typed in.
struct AnswerOverBox: View {
    let start: PageChatStart
    let chat: OpenChat
    let context: ScreenContext
    @State private var asks = QuestionAsks()
    @State private var needsYou: NeedsYouPresses
    @State private var sentOnScreen: SentRowsOnScreen
    /// The height of what the box holds, once laid out.
    @State private var whole: CGFloat = 0
    /// How far down it the box shows. Nil until it has been drawn.
    @State private var shownTo: CGFloat?
    @Environment(\.chatParts) private var parts

    /// The most height the words take before they scroll, so the page under
    /// them stays in view.
    private let most: CGFloat = 340

    init(start: PageChatStart, chat: OpenChat, context: ScreenContext) {
        self.start = start
        self.chat = chat
        self.context = context
        _needsYou = State(initialValue: NeedsYouPresses(acts: context.acts))
        _sentOnScreen = State(initialValue: SentRowsOnScreen(context: context))
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        VStack(alignment: .leading, spacing: Space.blocks) {
            head
            content
        }
        .padding(.top, Space.related)
        .padding([.horizontal, .bottom], Space.inCard)
        .background(shape.fill(Palette.sheet).dropShadow(.menu))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Text(verbatim: ChatWords.answer.text))
        .holdingRead(
            Calls.sessionGet, SessionGetParams(session: chat.session), in: context.source.loader
        )
        .task { await chat.timeline.open() }
        // Its chat was deleted, from the list or with the button in the answer.
        .onChange(of: context.source.store.sessions[chat.session] == nil) { _, isGone in
            if isGone { start.closeAnswer() }
        }
        .onDisappear {
            needsYou.leave()
            sentOnScreen.pageGone()
        }
        .environment(\.needsYouPresses, needsYou)
        .environment(
            \.chatPart,
            ChatPartContext(session: chat.session, chat: chat, closeMenu: {}, asks: asks))
    }

    private var head: some View {
        HStack(spacing: 0) {
            TextLink(ChatWords.openAsChat) { start.openAnswer() }
            Spacer(minLength: Space.inCard)
            IconButton(.close, ChatWords.closePanel, tip: ChatWords.closeAnswerTip) {
                start.closeAnswer()
            }
        }
    }

    @ViewBuilder private var content: some View {
        switch chat.page {
        case .reading: Phrase(ChatWords.reading, .note)
        case .failed: ChatNotRead(retry: { Task { await chat.timeline.readAgain() } })
        case .shown(let state):
            talk(state)
            above(state)
        }
    }

    /// It starts at the question and stays there while the answer is written, so the
    /// answer is read from its first word. The fade says that it goes on.
    private func talk(_ state: ChatState) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Space.blocks) {
                let rows = Array(state.newestExchange)
                ForEach(Array(zip(rows, [nil] + rows)), id: \.0.id) { row, above in
                    ChatRowView(
                        row: row, above: above, session: chat.session, chat: chat,
                        context: context
                    )
                    .onScreenWhenSent(row, in: sentOnScreen)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .onGeometryChange(for: CGFloat.self) {
                $0.size.height
            } action: {
                whole = $0
            }
        }
        .onScrollGeometryChange(for: CGFloat.self) {
            $0.visibleRect.maxY
        } action: { _, now in
            shownTo = now
        }
        .fadesAtFoot(hasMoreBelow: whole - (shownTo ?? most) > 1)
        .scrollBounceBehavior(.basedOnSize)
        .frame(height: min(whole, most))
    }

    /// What stands over the box in the chat's own page: a model that gave no
    /// answer, what the chat needs the owner for, and a send that was refused.
    @ViewBuilder private func above(_ state: ChatState) -> some View {
        if let stuck = state.stuck, case .noAnswer(let ended)? = stuck.ending {
            NoAnswerCard(notice: stuck, ended: ended, chat: chat, context: context)
                .onScreenOverTheBox(.notice(stuck), in: sentOnScreen)
            NeedsYouAfter()
        } else {
            NeedsYouHereView(place: .chat(chat.session), context: context)
        }
        ChatAbove(chat: chat, context: context)
        PartsHost(kind: .chatAboveComposer, plugged: parts, context: context)
    }
}
