// The permission mode in a chat's composer: the chip with the chat's mode,
// and the list it opens, "ChatMode". Picking a mode sends
// `session.set_mode`. In a chat that has read outside text the list says
// what still holds in a looser mode, "ChatModeOutside", and the service
// answers a move to a looser one with a challenge, drawn above the chip.

import Core
import Design
import LinkRecords
import SwiftUI

extension QuestionsViews {
    /// The mode chip in a chat's composer.
    @MainActor static let chatMode = PartViewLine(line: QuestionsRoutes.chatMode) { context in
        AnyView(QuestionsChatMode(context: context))
    }
}

/// The chat's mode chip, its list, and the act a pick sends. On the reader
/// the chip is drawn and cannot be changed.
struct QuestionsChatMode: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat
    @State private var isOpen: Bool
    @State private var control: ActControl<SessionSetModeParams, SessionSetModeReturns>?
    /// The last mode picked, which "Press again" sends again.
    @State private var picked: PermissionMode?

    init(context: ScreenContext) {
        self.context = context
        // A picture's fixture may draw the list open.
        _isOpen = State(initialValue: context.local[QuestionsLocalNames.modeOpen] == .bool(true))
        _control = State(initialValue: context.acts?.control(for: Calls.sessionSetMode))
    }

    var body: some View {
        if let chat, let session = context.source.store.sessions[chat.session] {
            QuestionsModeControl(
                menu: questionsModeMenu(inUse: session.mode, readOutside: session.readOutside),
                isOpen: $isOpen, pick: { send($0, in: chat.session) },
                openPermissions: questionsOpener(.settings(.permissions), context: context)
            )
            .disabled(control == nil)
            .onChange(of: chat.chat.modeAsks) { isOpen = true }
            .overlay(alignment: .bottomLeading) {
                if let control {
                    QuestionsModeAfter(
                        control: control, zone: context.zone,
                        pressAgain: {
                            if let picked { send(picked, in: chat.session) }
                        }
                    )
                    .frame(width: questionsModeCardWidth, alignment: .leading)
                    // An overlay offers the chip's own height, which cut the
                    // card's reason to one line; the card takes the height
                    // its lines need and grows up from the chip.
                    .fixedSize(horizontal: false, vertical: true)
                    .offset(y: -questionsModeListLift)
                }
            }
        }
    }

    private func send(_ mode: PermissionMode, in session: SessionId) {
        guard let control else { return }
        picked = mode
        Task { await control.press(SessionSetModeParams(session: session, mode: mode)) }
    }
}

/// Above the chip once a pick is past its press: the card of the service's
/// challenge, and the lines after the act with the presses they offer.
private struct QuestionsModeAfter: View {
    let control: ActControl<SessionSetModeParams, SessionSetModeReturns>
    let zone: DrawingZone
    let pressAgain: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let card = control.card {
                ChallengeCardView(
                    card: card, state: control.state, zone: zone,
                    confirm: { Task { await control.pressConfirming() } },
                    cancel: { control.cancel() })
            }
            if let after = actAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) {
                    offer in
                    switch offer {
                    case .pressAgain: pressAgain()
                    case .tryAgain: Task { await control.tryAgain() }
                    case .seeWhatWasSaved: control.seeWhatWasSaved()
                    case .openWorkingChat: break
                    }
                }
            }
        }
    }
}

/// The width of the card above the chip: the ask card's own width in a
/// chat.
private let questionsModeCardWidth: CGFloat = 520
