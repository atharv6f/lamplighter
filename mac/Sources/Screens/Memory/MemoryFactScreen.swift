// One fact's page. A held fact shows the outside text it came from, with
// "Keep" and "Discard". Any other fact shows the words it came from, the
// replies it shaped, and "Correct it" and "Forget it" while it is in use.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// One fact's page.
struct MemoryFactScreen: View {
    let context: ScreenContext
    @State private var acts: MemoryFactActs

    init(fact: MemoryId, context: ScreenContext) {
        self.context = context
        let acts = MemoryFactActs(fact: fact, loader: context.source.loader, acts: context.acts)
        // A picture of the correction open takes the typed words from its
        // fixture.
        if case .string(let typed) = context.local["memory.correcting"] {
            acts.correcting.open()
            acts.correcting.text = typed
        }
        _acts = State(initialValue: acts)
    }

    var body: some View {
        let state = memoryFactState(
            acts.read, sessions: context.source.store.sessions, now: context.now(),
            zone: context.zone)
        Group {
            switch state {
            case .loading:
                MemoryFactFrame(context: context) {
                    Phrase(MemoryWords.loading, .lead)
                } content: {
                    EmptyView()
                }
            case .failed:
                MemoryFactFrame(context: context) {
                    EmptyView()
                } content: {
                    MemoryReadFailed {
                        Task { await context.source.loader.tryAgain(Calls.memoryGet, acts.params) }
                    }
                }
            case .held(let held):
                MemoryHeldView(page: held, acts: acts, context: context)
            case .fact(let fact):
                MemoryInUseView(page: fact, acts: acts, context: context)
            }
        }
        .holdingRead(Calls.memoryGet, acts.params, in: context.source.loader)
        .onDisappear { acts.closed() }
    }
}

/// The page's frame: the way back to the memory page, and the title the
/// page hands in, which is often the fact's own words.
private struct MemoryFactFrame<Title: View, Content: View>: View {
    let context: ScreenContext
    @ViewBuilder let title: Title
    @ViewBuilder let content: Content

    var body: some View {
        PlacePage {
            title
        } back: {
            BackLink(MemoryWords.title) { context.navigation.back() }
        } content: {
            content
        }
    }
}

/// A held fact: why it is held, the chat it came from, the outside text it
/// came after when it did, "Keep" and "Discard".
private struct MemoryHeldView: View {
    let page: MemoryHeldPage
    let acts: MemoryFactActs
    let context: ScreenContext

    var body: some View {
        let maySend = context.memoryMaySend(Calls.memoryDecide)
        MemoryFactFrame(context: context) {
            MarkedTextView(page.text, role: .pageTitle, outsideLabel: ShellWords.fromOutside)
        } content: {
            Phrase(page.lead, .lead)
            if let chat = page.chat {
                LabelledPart(MemoryWords.chatItCameFrom) {
                    ListRow {
                        MemoryLineText(chat.title, role: .itemTitle)
                    } trailing: {
                        TextLink(MemoryWords.open) {
                            context.navigation.open(.chat(chat.session))
                        }
                    }
                }
            }
            if page.cameAfterOutside {
                LabelledPart(MemoryWords.textItCameFrom) {
                    if let source = page.source {
                        // Drawn in the box for outside text whatever its
                        // source says: this is the text the fact came after.
                        MarkedTextView(
                            boxed: source, role: .pairValue, outsideLabel: page.sourceLabel)
                    } else {
                        Phrase(MemoryWords.sourceNotKept, .note)
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.inCard) {
                // Discard first, as on the memory page's card.
                HStack(spacing: Space.blocks) {
                    MemoryActButton(
                        MemoryWords.discard, maySend: maySend, state: acts.decide?.state
                    ) {
                        Task { await acts.decide(page, keep: false) }
                    }
                    MemoryActButton(MemoryWords.keep, maySend: maySend, state: acts.decide?.state) {
                        Task { await acts.decide(page, keep: true) }
                    }
                }
                MemoryAfter(control: acts.decide, zone: context.zone)
                Phrase(page.foot, .note)
            }
        }
    }
}

/// A fact that is not held: where it came from, the replies it shaped, and
/// its controls while it is in use.
private struct MemoryInUseView: View {
    let page: MemoryFactPage
    let acts: MemoryFactActs
    let context: ScreenContext

    var body: some View {
        MemoryFactFrame(context: context) {
            MarkedTextView(page.text, role: .pageTitle, outsideLabel: ShellWords.fromOutside)
        } content: {
            LabelledPart(MemoryWords.whereItCameFrom) {
                VStack(alignment: .leading, spacing: Space.blocks) {
                    if let quote = page.quote {
                        ExactBox {
                            MemoryLineText(quote.label, role: .outsideSource)
                            MarkedTextView(
                                quote.words, role: .pairValue, outsideLabel: ShellWords.fromOutside)
                        }
                    }
                    if let source = page.source {
                        MarkedTextView(
                            source, role: .pairValue, outsideLabel: ShellWords.fromOutside)
                    }
                    Phrase(page.note, .note)
                }
            }
            LabelledPart(MemoryWords.repliesItShaped) {
                if page.usedIn.isEmpty {
                    Phrase(MemoryWords.noReplies, .note)
                } else {
                    VStack(alignment: .leading, spacing: Space.inCard) {
                        ForEach(Array(page.usedIn.enumerated()), id: \.offset) { _, use in
                            ListRow {
                                MemoryLineText(use.title, role: .itemTitle)
                            } detail: {
                                Phrase(use.detail, .itemDetail)
                            } trailing: {
                                TextLink(MemoryWords.open) {
                                    context.navigation.open(.chat(use.session))
                                }
                            }
                        }
                    }
                }
            }
            MemoryFactControls(page: page, acts: acts, context: context)
        }
    }
}

/// "Correct it", "Forget it" and "It still holds" while the fact is in use;
/// why it is not, when it is not.
private struct MemoryFactControls: View {
    let page: MemoryFactPage
    let acts: MemoryFactActs
    let context: ScreenContext

    var body: some View {
        switch page.inUse {
        case .no(let words, let reason):
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(words, .note)
                if let reason {
                    MarkedTextView(reason, role: .note, outsideLabel: ShellWords.fromOutside)
                }
            }
        case .yes:
            VStack(alignment: .leading, spacing: Space.inCard) {
                if acts.correcting.isOpen {
                    MemoryCorrectionForm(acts: acts)
                } else {
                    HStack(spacing: Space.blocks) {
                        if page.looksAgain {
                            MemoryActButton(
                                MemoryWords.stillHolds,
                                maySend: context.memoryMaySend(Calls.memoryConfirm),
                                state: acts.confirm?.state
                            ) { Task { await acts.stillHolds() } }
                        }
                        MemoryActButton(
                            MemoryWords.correctIt,
                            maySend: context.memoryMaySend(Calls.memoryAdd),
                            state: acts.correcting.control?.state
                        ) { acts.startCorrecting(page) }
                        MemoryActButton(
                            MemoryWords.forgetIt,
                            maySend: context.memoryMaySend(Calls.memoryForget),
                            state: acts.forget?.state
                        ) { Task { await acts.forgetIt() } }
                    }
                }
                MemoryAfter(control: acts.forget, zone: context.zone)
                MemoryAfter(control: acts.confirm, zone: context.zone)
                Phrase(MemoryWords.factFoot, .note)
            }
        }
    }
}

/// Under a control once its act is past its press: the card of the
/// service's challenge, where it asks the owner to confirm, then the lines
/// after the act.
struct MemoryAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>?
    let zone: DrawingZone
    /// The card's confirming press, where the page does more once it is
    /// confirmed; else the control's own.
    var confirm: (@MainActor () async -> Void)? = nil

    var body: some View {
        if let control, let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
                confirm: {
                    Task {
                        if let confirm { await confirm() } else { await control.pressConfirming() }
                    }
                },
                cancel: { control.cancel() })
        }
        if let control,
            let after = actAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .tryAgain: Task { await control.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .pressAgain, .openWorkingChat: break
                }
            }
        }
    }
}
