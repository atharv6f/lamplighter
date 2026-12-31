// The page before leaving safe mode: one card that lists every message that
// came while the service ran nothing, with its time and its chat, then "Run
// them", "Set them aside" and "Stay in safe mode", and what setting aside
// means. Both ways of leaving press one act with the ids the card drew; the
// card of the service's challenge and the lines after the act come under
// the buttons.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page before leaving safe mode.
struct SafeModeResumeView: View {
    let context: ScreenContext
    @State private var resume: SafeModeResume

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .leaveSafeMode) { _, _, context in
        AnyView(SafeModeResumeView(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        // Made here so the first frame already has its act. SwiftUI keeps the
        // first one; one made by a redraw is dropped.
        _resume = State(
            initialValue: SafeModeResume(acts: context.acts, navigation: context.navigation))
    }

    var body: some View {
        let page = safeModeResumeState(store: context.source.store, zone: context.zone)
        SafeModeResumeCard {
            Text(verbatim: page.heading.text)
                .textStyle(.pageTitle)
                .foregroundStyle(Palette.ink)
                .accessibilityAddTraits(.isHeader)
            if page.inSafeMode {
                if !page.messages.isEmpty {
                    Phrase(ChatsInOrderWords.waitingLead, .lead)
                    RowList {
                        ForEach(page.messages, id: \.id) { SafeModeResumeRowView(row: $0) }
                    }
                }
                buttons(page)
                if let control = resume.control {
                    SafeModeResumeAfter(resume: resume, control: control, zone: context.zone)
                }
                if !page.messages.isEmpty {
                    Phrase(ChatsInOrderWords.setAsideStays, .note)
                }
            } else {
                Phrase(ChatsInOrderWords.notInSafeMode, .lead)
            }
        }
        .holdingRead(Calls.sessionWaiting, SessionWaitingParams(), in: context.source.loader)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear { resume.control?.leave() }
    }

    /// "Run them" and "Set them aside" at the left, "Stay in safe mode" at
    /// the right. With no message there is one way to leave. The reader has no
    /// act, so it draws only the way back.
    private func buttons(_ page: SafeModeResumeState) -> some View {
        let sending = resume.control?.state.isAtAnEnd == false
        // "Stay in safe mode" stands at the card's right edge, as the canvas
        // draws it; the card is wide enough for the three on one line.
        return HStack(spacing: Space.blocks) {
            if resume.control != nil {
                ActButton(
                    page.messages.isEmpty
                        ? ChatsInOrderWords.leaveSafeMode : ChatsInOrderWords.runThem,
                    kind: .ink,
                    state: sending && resume.settingAside == false ? .sending : .ready
                ) {
                    Task { await resume.runThem(page) }
                }
                .disabled(sending)
                if !page.messages.isEmpty {
                    ActButton(
                        ChatsInOrderWords.setThemAside, kind: .line,
                        state: sending && resume.settingAside == true ? .sending : .ready
                    ) {
                        Task { await resume.setThemAside(page) }
                    }
                    .disabled(sending)
                }
            }
            Spacer(minLength: 0)
            Button {
                resume.stay()
            } label: {
                Text(verbatim: ChatsInOrderWords.stayInSafeMode.text)
            }
            .buttonStyle(.canvas(.line, height: .regular))
        }
    }
}

/// The card standing alone in the middle of the page, as the canvas draws
/// it: 640 points at most, with room around it.
private struct SafeModeResumeCard<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) { content }
            .padding(.vertical, Space.cards)
            .padding(.horizontal, Space.parts)
            .frame(maxWidth: 640, alignment: .leading)
            .background(Palette.sheet, in: RoundedRectangle(cornerRadius: Radius.card))
            .overlay(RoundedRectangle(cornerRadius: Radius.card).stroke(Palette.line))
            .dropShadow(.card)
            .padding(.vertical, Space.page)
            .padding(.horizontal, Space.parts)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// A waiting message: its time, then its chat over its words.
private struct SafeModeResumeRowView: View {
    let row: SafeModeResumeRow

    var body: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            // A column of times, as "1:42 PM".
            When(row.time, width: 72)
            VStack(alignment: .leading, spacing: Space.inControl) {
                switch row.chat {
                case .chat(let name): ChatsInOrderChatName(name: name, role: .itemTitle)
                case .fromPhone: Phrase(ChatsInOrderWords.fromYourPhone, .itemTitle)
                }
                MarkedTextView(row.text, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
            }
        }
    }
}

/// Under the buttons, once the act is past its press: the card of the
/// service's challenge, and the lines after the act with the presses they
/// offer. A refused press draws no "Press again": the page under it is
/// already the list as it is now, and its own buttons press again.
private struct SafeModeResumeAfter: View {
    let resume: SafeModeResume
    let control: ActControl<ServiceResumeParams, ServiceResumeReturns>
    let zone: DrawingZone

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
                confirm: { Task { await resume.confirm() } }, cancel: { control.cancel() })
        }
        if let after = actAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .tryAgain: Task { await resume.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .pressAgain, .openWorkingChat: break
                }
            }
        }
    }
}
