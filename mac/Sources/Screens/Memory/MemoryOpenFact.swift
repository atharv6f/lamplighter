// A fact open in its place on the memory page: where it came from, with the way
// to the message that says it, and "Change" and "Forget". A fact that waits for
// the owner's OK also shows the outside text it came after. A fact the page was
// opened at that is no longer in use is shown with why.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A fact open under its row or in its card.
struct MemoryOpenFact: View {
    let fact: MemoryId
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        MemoryFactRead(fact: fact, context: context) { shown, acts in
            MemoryFactDetails(shown: shown, acts: acts, page: page, context: context)
        }
    }
}

/// The fact the page was opened at when it is no longer in use: its words,
/// where it came from, and why it isn't used.
struct MemoryFactOutOfUse: View {
    let fact: MemoryId
    let context: ScreenContext

    var body: some View {
        MemoryFactRead(fact: fact, context: context) { shown, _ in
            MarkedTextView(shown.text, role: .memoryLine, outsideLabel: ShellWords.fromOutside)
            MemoryFrom(shown: shown, context: context)
            if case .no(let words, let reason) = shown.inUse {
                Phrase(words, .note)
                if let reason {
                    MarkedTextView(reason, role: .note, outsideLabel: ShellWords.fromOutside)
                }
            }
        }
    }
}

/// Holds the read and the presses of one fact while it is open, and draws what
/// is handed in once the fact has come.
private struct MemoryFactRead<Content: View>: View {
    let context: ScreenContext
    let content: (MemoryFactPage, MemoryFactActs) -> Content
    @State private var acts: MemoryFactActs

    init(
        fact: MemoryId, context: ScreenContext,
        @ViewBuilder content: @escaping (MemoryFactPage, MemoryFactActs) -> Content
    ) {
        self.context = context
        self.content = content
        let acts = MemoryFactActs(fact: fact, loader: context.source.loader, acts: context.acts)
        // A picture of the correction open takes the typed words from its
        // fixture, which holds the fact already.
        if case .string(let typed) = context.local["memory.correcting"],
            case .fact(let shown) = Self.state(acts, context)
        {
            acts.correcting.open(on: shown)
            acts.correcting.text = typed
        }
        _acts = State(initialValue: acts)
    }

    private static func state(_ acts: MemoryFactActs, _ context: ScreenContext) -> MemoryFactState {
        memoryFactState(
            acts.read, sessions: context.source.store.sessions,
            hasPaidModel: context.source.loader.hasPaidModel, now: context.now(),
            zone: context.zone)
    }

    var body: some View {
        // A stack holds the read, since a fact still loading is no view.
        VStack(alignment: .leading, spacing: Space.blocks) {
            switch Self.state(acts, context) {
            case .loading: EmptyView()
            case .failed:
                MemoryReadFailed {
                    Task { await context.source.loader.tryAgain(Calls.memoryGet, acts.params) }
                }
            case .fact(let shown):
                VStack(alignment: .leading, spacing: Space.blocks) { content(shown, acts) }
                    .comesClearOfTheFoot()
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .holdingRead(Calls.memoryGet, acts.params, in: context.source.loader)
        .holdingModels(in: context.source.loader)
        .onDisappear { acts.closed() }
    }
}

/// Where the fact came from and what the owner can do with it.
private struct MemoryFactDetails: View {
    let shown: MemoryFactPage
    let acts: MemoryFactActs
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        if acts.correcting.isOpen {
            MemoryCorrectionForm(acts: acts) { page.open = $0 }
        } else {
            HStack(alignment: .firstTextBaseline, spacing: Space.cards) {
                MemoryFrom(shown: shown, context: context)
                    .frame(maxWidth: .infinity, alignment: .leading)
                // A fact that waits has the controls of its card.
                if shown.inUse == .yes { controls }
            }
        }
        if let note = shown.note { Phrase(note, .note) }
        switch shown.source {
        case .text(let source):
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(MemoryWords.textItCameAfter, .label)
                // Drawn in the box for outside text whatever its source says:
                // this is the text the fact came after.
                MarkedTextView(
                    boxed: source, role: .pairValue, outsideLabel: ShellWords.fromOutside)
            }
        case .notKept: Phrase(MemoryWords.sourceNotKept, .note)
        case nil: EmptyView()
        }
        MemoryAfter(control: acts.confirm, zone: context.zone)
        MemoryAfter(control: acts.share, zone: context.zone)
        MemoryAfter(
            control: page.forgets[shown.id], zone: context.zone,
            tryAgain: { await page.tryForgetAgain(shown.id) })
    }

    @ViewBuilder private var controls: some View {
        if shown.onlyOnThisMac {
            MemoryActLink(
                MemoryWords.useInEveryChat,
                maySend: context.memoryMaySend(Calls.memoryUseInEveryChat),
                state: acts.share?.state
            ) { Task { await acts.useInEveryChat(shown: shown.rev) } }
        }
        if shown.looksAgain {
            MemoryActLink(
                MemoryWords.stillHolds, maySend: context.memoryMaySend(Calls.memoryConfirm),
                state: acts.confirm?.state
            ) { Task { await acts.stillHolds() } }
        }
        MemoryActLink(
            MemoryWords.change, maySend: context.memoryMaySend(Calls.memoryAdd),
            state: acts.correcting.control?.state
        ) { acts.correcting.open(on: shown) }
        MemoryActLink(
            MemoryWords.forget, maySend: context.memoryMaySend(Calls.memoryForget),
            state: page.forgets[shown.id]?.state
        ) { Task { await page.forget(shown.id) } }
    }
}

/// "From Flights to Porto, Sunday", which opens the chat when there is one to
/// open.
private struct MemoryFrom: View {
    let shown: MemoryFactPage
    let context: ScreenContext

    var body: some View {
        if let route = shown.opens, context.opens(route) {
            Button {
                context.navigation.open(route)
            } label: {
                MemoryLineText(shown.from, role: .note)
            }
            .buttonStyle(.press(.link))
            .accessibilityAddTraits(.isLink)
        } else {
            MemoryLineText(shown.from, role: .note)
        }
    }
}
