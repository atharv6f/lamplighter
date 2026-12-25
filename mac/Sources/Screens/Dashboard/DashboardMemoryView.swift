// The dashboard's view of the memory: the facts that wait for the owner's OK,
// each with "Keep" and "Discard", those to look at again, each with "Still
// true", then those that runs looked up last.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The view, or where its read stands.
struct DashboardMemoryView: View {
    let context: ScreenContext
    /// The memory page's own presses, for its card of a fact that waits.
    @State private var page: MemoryPage

    init(context: ScreenContext) {
        self.context = context
        _page = State(
            initialValue: MemoryPage(loader: context.source.loader, acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let read = dashboardMemory(
            loader.list(Calls.memoryList, MemoryPage.list),
            sessions: context.source.store.sessions, now: context.now(), zone: context.zone)
        // A stack holds the read, since a list still loading is no view.
        VStack(alignment: .leading, spacing: Space.page) {
            SkillsShown(
                read: read,
                tryAgain: { Task { await loader.tryAgain(Calls.memoryList, MemoryPage.list) } }
            ) { shown in
                DashboardPart(heading: DashboardWords.toCheck) {
                    if shown.nothingToCheck { Phrase(DashboardWords.nothingToCheck, .note) }
                    VStack(spacing: Space.inCard) {
                        ForEach(shown.held) {
                            MemoryHeldCardView(card: $0, page: page, context: context)
                        }
                        ForEach(shown.toCheck) { DashboardFactCard(fact: $0, context: context) }
                    }
                }
                DashboardLately(
                    heading: DashboardWords.factsLately, uses: shown.lately, context: context)
            }
        }
        // Every page of it: a fact to look at may be on any of them.
        .holdingWholeList(Calls.memoryList, MemoryPage.list, in: loader)
        .onDisappear { page.closed() }
    }
}

/// A fact to look at again. "Still true" is pressed here, and "Change" opens
/// the fact.
private struct DashboardFactCard: View {
    let fact: DashboardFact
    let context: ScreenContext
    @State private var acts: MemoryFactActs

    init(fact: DashboardFact, context: ScreenContext) {
        self.fact = fact
        self.context = context
        _acts = State(
            initialValue: MemoryFactActs(
                fact: fact.id, loader: context.source.loader, acts: context.acts))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ListRow(
                title: {
                    MarkedTextView(
                        fact.text, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
                },
                detail: { Phrase(fact.line, .itemDetail) },
                trailing: {
                    HStack(spacing: Space.related) {
                        Button(action: { context.navigation.open(.memoryFact(fact.id)) }) {
                            Text(verbatim: DashboardWords.change.text)
                        }
                        .buttonStyle(.canvas(.line, height: .small))
                        .disabled(!context.opens(.memoryFact(fact.id)))
                        MemoryActButton(
                            MemoryWords.stillHolds, height: .small,
                            maySend: context.memoryMaySend(Calls.memoryConfirm),
                            state: acts.confirm?.state
                        ) { Task { await acts.stillHolds() } }
                    }
                })
            MemoryAfter(control: acts.confirm, zone: context.zone)
        }
        .onWhiteSheet(padding: Space.cards)
        .onDisappear { acts.closed() }
    }
}
