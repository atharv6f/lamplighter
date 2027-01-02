// The home page: the lamp and its heading, and the composer that starts a chat,
// with the card of a challenge and the lines after its act
// under it. Other areas plug in lines under the heading, controls in the
// composer, and starts of their own kind and the folders under it. "Main",
// "MainLocal", "Starting", "Reading", "SafeMode", "ModelDown" and
// "ModelDownLocal" are this page under the bands the shell draws; under "Not
// running" its composer waits for the service.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The home page.
struct HomeView: View {
    let context: ScreenContext
    /// The parts other areas plug into the home page that the gate let in.
    let parts: [PartLine]
    @State private var start: HomeStart
    /// The presses of the menu beside the send button.
    @State private var answering: NewChatAnswering

    /// The route's view line. A new source, such as the reader after the
    /// service stopped, gets a page of its own, since its act runner is
    /// another. So does every move of the shell, so "New chat" pressed on
    /// the home page starts afresh, also from a start of another kind.
    static let line = ViewLine(route: .home) { _, parts, context in
        AnyView(
            HomeView(context: context, parts: parts)
                .id(
                    HomePageKey(
                        source: ObjectIdentifier(context.source), moves: context.navigation.moves)))
    }

    init(context: ScreenContext, parts: [PartLine]) {
        self.context = context
        self.parts = parts
        // Made here rather than when the page appears, so the first frame
        // already has its composer. SwiftUI keeps the first one; a later one
        // made by a redraw is dropped, and its control with it.
        let start = HomeStart(
            acts: context.acts, navigation: context.navigation, unsent: context.acts?.newChat)
        // A picture can show repositories picked; the app's own `local`
        // holds none.
        if case .array(let picked) = context.local[QuestionsLocalNames.reposPicked] {
            for case .string(let repo) in picked where !start.repos.contains(repo) {
                start.pickOrLetGo(repo: repo)
            }
        }
        _start = State(initialValue: start)
        let answering = NewChatAnswering(
            start: start, acts: context.acts, loader: context.source.loader)
        // A picture's fixture may hold the menu open.
        answering.isMenuOpen = context.local["home.picking_model"] == .bool(true)
        _answering = State(initialValue: answering)
    }

    var body: some View {
        let home = homeState(
            state: context.state, store: context.source.store,
            modelDown: context.source.loader.modelDown)
        HomeCentre {
            if !start.startsHere,
                !PartsHost.drawn(.homeCentre, plugged: parts, views: context.partViews).isEmpty
            {
                // The chosen start's area draws the centre: its title, its
                // composer or form, and its links. With no such part let in,
                // as when the service stopped listing its capability, the
                // page's own centre stays.
                PartsHost(kind: .homeCentre, plugged: parts, context: context)
            } else {
                ownCentre(home)
            }
        }
        // Most starts of another kind have a composer of their own, with no
        // place for a file.
        .takesFiles(start.startsHere ? start.attachments : nil)
        .opensImages(from: context.source.imageFiles)
        .composerTakesTheKeyboard()
        .environment(\.homeStartState, start)
        .holdingModels(in: context.source.loader)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            start.leave()
            answering.leave()
        }
    }

    /// The page's own centre: the heading and its lines, the composer that
    /// starts a plain chat, the starts of other kinds, and the folders.
    @ViewBuilder private func ownCentre(_ home: HomeState) -> some View {
        Greeting(
            start.setsUpAJob ? JobsWords.whatToLookAfter : HomeWords.heading,
            lamp: context.lamp.light.look
        ) {
            PartsHost(kind: .homeAttention, plugged: parts, context: context)
            // The shell came home because the chat it showed was deleted.
            if context.navigation.leftADeletedChat {
                Phrase(ChatWords.deleted, .note)
            }
            // What a message sent now meets takes the place of the quiet
            // line: in safe mode, or with the only model down, it is what
            // the owner needs before sending.
            if let sentNow = home.sentNow {
                Phrase(sentNow, .note)
            } else if !start.setsUpAJob {
                PartsHost(kind: .homeQuiet, plugged: parts, context: context)
            }
            PartsHost(kind: .homeLocalModel, plugged: parts, context: context)
        }
        if home.composer != .leftOut {
            VStack(spacing: Space.blocks) {
                HomeComposer(start: start, answering: answering, home: home, context: context) {
                    PartsHost(kind: .homeComposer, plugged: parts, context: context)
                }
                .overlay(alignment: .topLeading) {
                    PartsHost(kind: .homeComposerList, plugged: parts, context: context)
                }
                ModelUseAfter(presses: answering.own.adding)
                NewChatsAfter(presses: answering.forNewChats)
            }
            .onChange(of: answering.own.adding.isGiven) { Task { await answering.own.added() } }
            .onChange(of: answering.own.adding.isGiving) { _, isGiving in
                start.waitsForModel = isGiving
            }
            .tourSpot(.page)
            // A list opened from the composer hangs over what comes next.
            .zIndex(1)
            // The starts of a chat of another kind, side by side under
            // the composer. With none plugged in there is no row: an
            // empty one would still take the page's space between parts.
            // Once a new job is chosen there is no other to pick.
            if !start.setsUpAJob,
                !PartsHost.drawn(.homeStart, plugged: parts, views: context.partViews).isEmpty
            {
                HStack(spacing: Space.related) {
                    PartsHost(kind: .homeStart, plugged: parts, context: context)
                }
            }
            if !start.setsUpAJob {
                PartsHost(kind: .homeFolders, plugged: parts, context: context)
            }
        }
        if start.pressedForCode {
            if let control = start.codeControl {
                StartAfter(start: start, control: control, context: context)
            }
        } else if let control = start.control {
            StartAfter(start: start, control: control, context: context)
        }
    }

}

/// What makes the home page a page of its own: the source it is drawn from,
/// and the shell's count of moves.
private struct HomePageKey: Hashable {
    let source: ObjectIdentifier
    let moves: Int
}

extension EnvironmentValues {
    /// The home page's start, for the parts other areas plug into the home
    /// page: the mode control sets its mode, and a start of another kind
    /// chooses itself. Nil outside the home page.
    @Entry var homeStartState: HomeStart? = nil
}

/// The composer on the home page, with the controls other areas plug in and
/// the round button. It is off while the service
/// cannot take a first message.
private struct HomeComposer<Plugged: View>: View {
    @Bindable var start: HomeStart
    let answering: NewChatAnswering
    let home: HomeState
    let context: ScreenContext
    @ViewBuilder let plugged: Plugged

    var body: some View {
        let sends = home.composer.sends
        Composer(
            HomeWords.message, prompt: home.prompt, text: $start.draft, onReturn: send,
            added: {
                DraftLinksRow(links: start.links, loader: context.source.loader)
                DraftAttachments(added: start.attachments, context: context)
            },
            note: {
                if let note { AttachmentsNoteLine(note: note, changeModel: changeModel) }
                SentOutLine(line: sendsOut)
                LinksTooManyLine(links: start.links)
            },
            controls: {
                AddButton(added: start.attachments, picking: context.takesLinks ? start : nil)
                plugged
            },
            send: {
                if let menu { NewChatAnswerMenu(menu: menu, answering: answering) }
                SendButton(.send, HomeWords.send, tip: ActWords.sendTip, action: send)
                    .disabled(
                        !start.hasMessage || note?.holdsMessage == true || start.isSending)
            }
        )
        .linksThings(in: context.takesLinks ? start : nil, asking: context.source.loader)
        .disabled(!sends)
        .overlay { DropHere() }
    }

    private var menu: AnswerMenu? {
        context.source.answerMenu(own: start.model, picked: start.how, typed: answering.typed)
    }

    /// What "Change model" does: the menu beside the send button, or the
    /// settings where there is none.
    private var changeModel: (() -> Void)? {
        menu == nil ? context.openModels : { answering.isMenuOpen = true }
    }

    private var note: AttachmentsNote? {
        context.attachmentsNote(start.attachments, model: start.model, isKept: false)
    }

    private func send() {
        guard note?.holdsMessage != true else { return }
        context.source.loader.send(start)
    }

    private var sendsOut: JobsLine? { context.source.loader.sendsOut(start) }
}

extension ReadLoader {
    /// Sends the first message. What the page says as the owner presses is their
    /// yes.
    func send(_ start: HomeStart) {
        let sendOut = sendsOut(start) != nil
        let lettingOut = goesOut(start.pickedSkill, to: paidModel(own: start.model))
        Task { await start.send(sendOut: sendOut, lettingOut: lettingOut) }
    }

    /// Which things kept on this Mac go to a paid model with the first message.
    func sendsOut(_ start: HomeStart) -> JobsLine? {
        willBeSent(start.links.all, skill: start.pickedSkill, to: paidModel(own: start.model))
    }
}

/// Under the composer, once the start is past its press: the card of the
/// service's challenge, and the lines after the act with the presses they
/// offer. The working chat's press is not drawn: the home page knows no chat
/// at work. A start of another kind draws it under its own composer.
struct StartAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let start: HomeStart
    let control: ActControl<Params, Returns>
    let context: ScreenContext

    var body: some View {
        parts.onChange(of: control.state) { _, state in
            Task {
                await context.source.loader.askAgain(
                    of: start.links.all, skill: start.pickedSkill, after: state)
            }
        }
    }

    @ViewBuilder private var parts: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state,
                confirm: { Task { await start.confirm() } }, cancel: { control.cancel() })
        }
        if let after = startAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .pressAgain:
                    context.source.loader.send(start)
                case .tryAgain: Task { await start.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }
}

/// The home page's words.
private enum HomeWords {
    static let heading: AppWords = "What should I take care of?"
    /// What VoiceOver calls the composer's field.
    static let message: AppWords = "Message"
    static let send: AppWords = "Send"
}
