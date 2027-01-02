// The box at the foot of a page, where the owner types without opening a chat
// first. The pages of jobs, facts and skills have one of their own, and the
// router gives one to every other page that takes it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The box, with what the last message from it came to above it.
struct PageChatBox<After: View, Controls: View>: View {
    let prompt: AppWords
    @Binding var draft: String
    let maySend: Bool
    let send: () -> Void
    /// Stops the answer being written over the box. Nil while none is.
    var stop: (() -> Void)?
    /// Says that the page's thing is sent to a paid model, when it is.
    var sendsOut: AccountLine?
    @ViewBuilder let after: After
    @ViewBuilder let controls: Controls

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            after
            Composer(
                ChatWords.message, prompt: prompt, text: $draft, onReturn: send,
                added: { EmptyView() },
                note: {
                    if let sendsOut {
                        AccountLineView(sendsOut, role: .notice).noteUnderTheDraft()
                    }
                },
                controls: { controls },
                send: {
                    if let stop, !maySend {
                        SendButton(.stop, ChatWords.stop, tip: ActWords.stopTip, action: stop)
                    } else {
                        SendButton(.send, ChatWords.send, tip: ActWords.sendTip, action: send)
                            .disabled(!maySend)
                    }
                })
        }
    }
}

/// The box whose message starts a new chat, on the page's thing if it has one.
struct PageChatStartBox<Controls: View>: View {
    let prompt: AppWords
    @Bindable var start: PageChatStart
    /// A chat the page is about already, which the message then goes into.
    let goingOnIn: SessionId?
    let context: ScreenContext
    @ViewBuilder let controls: Controls

    init(
        _ prompt: AppWords, start: PageChatStart, goingOnIn: SessionId? = nil,
        context: ScreenContext, @ViewBuilder controls: () -> Controls = { EmptyView() }
    ) {
        self.prompt = prompt
        self.start = start
        self.goingOnIn = goingOnIn
        self.context = context
        self.controls = controls()
    }

    var body: some View {
        PageChatBox(
            prompt: prompt, draft: $start.draft,
            maySend: start.maySend, send: send, stop: stop, sendsOut: sendsOut
        ) {
            if let chat = start.answer {
                AnswerOverBox(start: start, chat: chat, context: context)
                    .id(chat.session)
            }
            PageChatStartAfter(start: start, sendAgain: send, openModels: context.openModels)
        } controls: {
            controls
        }
        .off(context.acts == nil ? ActWords.notRunning : nil)
        .holdingModels(in: context.source.loader)
    }

    /// What the page's thing goes to. A chat that goes on was told already.
    private var sendsOut: AccountLine? {
        start.answer == nil && goingOnIn == nil ? context.source.loader.sendsOut(start.thing) : nil
    }

    private var stop: (() -> Void)? {
        guard let run = start.stops, let chat = start.answer else { return nil }
        return { Task { await chat.stopRun(run) } }
    }

    private func send() {
        let sendOut = sendsOut != nil
        Task { await start.send(sendOut: sendOut, to: goingOnIn) }
    }
}

/// What a start came to, when it did not open its chat.
struct PageChatStartAfter: View {
    let start: PageChatStart
    let sendAgain: @MainActor () -> Void
    let openModels: (() -> Void)?

    var body: some View {
        if let control = start.control {
            PageActAfter(
                control: control, confirm: { await start.confirm() },
                tryAgain: { await start.tryAgain() }, openModels: openModels,
                pressAgain: sendAgain)
        }
    }
}

/// The box of a page that is on no one thing. Left out while the service has no
/// chats to start, since the list itself needs none.
struct ListPageChatBox: View {
    let prompt: AppWords
    /// The thing open in its place in the list, which the chat is then about.
    let about: PageThing?
    let context: ScreenContext
    @State private var start: PageChatStart

    init(
        _ prompt: AppWords, page: BoxPage? = nil, in folder: FolderId? = nil,
        beginning: AppWords = "", about: PageThing? = nil, context: ScreenContext
    ) {
        self.prompt = prompt
        self.about = about
        self.context = context
        // A chat begun on a folder's page is one the owner files there to go on
        // with, so it opens.
        let source = context.source, acts = context.acts
        let answer: @MainActor @Sendable (SessionId) -> OpenChat = {
            OpenChat(session: $0, source: source, acts: acts)
        }
        let answersHere = folder == nil ? answer : nil
        let start = PageChatStart(
            on: about, page: page, in: folder, beginning: beginning.text,
            acts: context.acts, navigation: context.navigation, answersHere: answersHere)
        // Only the pictures' fixtures say this.
        if case .string(let session) = context.local["page.answer"] {
            start.show(SessionId(rawValue: session))
        }
        _start = State(initialValue: start)
    }

    var body: some View {
        if context.source.store.facts?.offers("sessions") == true {
            PageChatStartBox(prompt, start: start, context: context)
                .onChange(of: about) { start.thing = about }
                .onDisappear { start.leave() }
        }
    }
}
