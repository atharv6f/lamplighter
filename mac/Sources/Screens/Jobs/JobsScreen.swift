// The page of jobs: a card for each job with where it stands, the first across
// the page and the rest in two columns. What needs the owner comes first, then
// what is new. Under the cards are the jobs that are over, folded away, and the
// drafts not saved. A card opens its job, whose page holds every control, and has
// a menu with "Delete". New job opens the home page's box, which asks what the job
// should look after; the box at this page's foot asks the same.
// A job that keeps a page or a sheet up to date has a picture of it on its card.
//
// Under the cards come the checks, which live in chats and have no page.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of jobs.
struct JobsScreen: View {
    let context: ScreenContext

    static let line = ViewLine(route: .jobs) { _, _, context in
        AnyView(JobsScreen(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        PlacePage(
            JobsWords.jobs, width: .wide, action: { newJob },
            foot: { ListPageChatBox(JobsWords.whatToLookAfter, page: .jobs, context: context) }
        ) {
            if context.source.store.status?.pausedSince != nil {
                JobsPausedNotice(context: context)
            }
            JobsListView(
                list: jobsListState(
                    list: loader.state(Calls.jobList, JobListParams()),
                    newest: loader.state(Calls.jobNewest, JobNewestParams()),
                    left: context.source.jobFormsLeft.rows, store: context.source.store,
                    now: context.now(), zone: context.zone),
                context: context, tryAgain: tryAgain)
        }
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
        .holdingRead(Calls.jobNewest, JobNewestParams(), in: loader)
    }

    /// A job starts as a chat, so there is none to start on a service with no
    /// chats, nor on the reader.
    @ViewBuilder private var newJob: some View {
        if context.source.store.facts?.offers("sessions") == true {
            Button(JobsWords.newJob.text) {
                context.navigation.openHome(choosing: JobsRoutes.setUpStart)
            }
            .buttonStyle(.canvas(.ink))
            .off(context.acts == nil ? ActWords.notRunning : nil)
        }
    }

    private func tryAgain() {
        let loader = context.source.loader
        Task {
            await loader.tryAgain(Calls.jobList, JobListParams())
            await loader.tryAgain(Calls.jobNewest, JobNewestParams())
        }
    }
}

/// While everything is paused: that no job runs, and the way on.
private struct JobsPausedNotice: View {
    let context: ScreenContext
    @State private var pauseSwitch: PauseSwitch

    init(context: ScreenContext) {
        self.context = context
        _pauseSwitch = State(initialValue: PauseSwitch(acts: context.acts))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Notice(JobsWords.allPaused) {
                Button(JobsWords.resumeAll.text) {
                    Task { await pauseSwitch.flipped(to: false) }
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!pauseSwitch.takesPress)
            }
            if let resume = pauseSwitch.resume {
                PageActAfter(
                    control: resume,
                    tryAgain: { await resume.tryAgain() },
                    pressAgain: { Task { await pauseSwitch.flipped(to: false) } })
            }
        }
        .onDisappear { pauseSwitch.resume?.leave() }
    }
}

/// The page's parts, or where its reads stand.
private struct JobsListView: View {
    let list: JobsList
    let context: ScreenContext
    let tryAgain: () -> Void

    var body: some View {
        switch list {
        case .loading:
            // Nothing is drawn while the list is read: an empty page, not a
            // word that would flash and go.
            EmptyView()
        case .failed(let failure):
            JobsReadFailedView(failure, tryAgain: tryAgain)
        case .loaded(let page) where page.isEmpty:
            Phrase(JobsWords.noJobs, .lead)
        case .loaded(let page):
            if let first = page.cards.first {
                VStack(spacing: Space.inCard) {
                    JobsCardTile(tile: first, context: context)
                        .fixedSize(horizontal: false, vertical: true)
                    TileGrid(items: Array(page.cards.dropFirst()), columns: 2) {
                        JobsCardTile(tile: $0, context: context)
                    }
                }
            }
            if !page.checks.isEmpty { CheckListView(checks: page.checks, context: context) }
            if !page.finished.isEmpty {
                JobsFinishedView(finished: page.finished, context: context)
            }
            if !page.drafts.isEmpty { drawn(page.drafts) }
        }
    }

    private func drawn(_ drafts: [JobsDraftRow]) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(JobsWords.notSaved, .partHead)
            RowList {
                ForEach(drafts, id: \.draft) { row in
                    JobsRowView(name: row.name, detail: JobsLine(row.words)) {
                        context.navigation.open(row.opens)
                    }
                    .deletable(row.isHeld && context.canDelete(by: Calls.jobDiscardDraft)) {
                        context.askToDelete(draft: row)
                    }
                }
            }
        }
    }
}

/// One job's card, pressed anywhere.
private struct JobsCardTile: View {
    let tile: JobsTile
    let context: ScreenContext

    var body: some View {
        // Three lines, and under them what the job keeps up to date.
        TileButton(isOpen: context.opens(.job(tile.id)), minHeight: 72) {
            context.navigation.open(.job(tile.id))
        } words: {
            HStack(spacing: Space.related) {
                RecordTextView(tile.name, role: .jobsName)
                Spacer(minLength: 0)
                // The menu's dots stand in the mark's corner.
                if let mark = tile.mark { JobsMarkView(mark: mark).givesWayToRowDots() }
            }
            JobsLineView(tile.headline, role: .jobsStands)
            if let line = tile.line { JobsLineView(line, role: .itemDetail) }
            if let kept = tile.keeps {
                // Another artifact is another picture.
                ArtifactPicture(of: kept, height: 132, context: context).id(kept)
                    .padding(.top, Space.related)
            }
        }
        .deletable(
            context.canDelete(by: Calls.jobRemove), at: .topTrailing, inset: Space.blocks
        ) { context.askToDelete(job: tile.id) }
        .tourSpot(.page, when: tile.id == TourExample.job)
    }
}

/// "Needs you" or "New", with its dot.
private struct JobsMarkView: View {
    let mark: JobsTileMark

    var body: some View {
        HStack(spacing: Space.related) {
            switch mark {
            case .needsYou:
                Dot(.needs, size: .size7)
                Phrase(mark.words, .jobsNeedsYou)
            case .new:
                Dot(.pass, size: .size7)
                Phrase(mark.words, .jobsNew)
            }
        }
        .fixedSize()
    }
}

/// The jobs that are over, folded under one line.
private struct JobsFinishedView: View {
    let finished: [JobsTile]
    let context: ScreenContext
    @State private var isOpen = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Button {
                isOpen.toggle()
            } label: {
                HStack(spacing: Space.related) {
                    Phrase(JobsWords.finished, .partHead)
                    Phrase(countWords(finished.count), .note)
                    Spacer(minLength: 0)
                    Chevron().rotationEffect(.degrees(isOpen ? 90 : 0))
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            .accessibilityValue(
                Text(verbatim: isOpen ? ChatWords.shown.text : ChatWords.closed.text))
            if isOpen {
                RowList {
                    ForEach(finished) { tile in
                        JobsRowView(name: tile.name, detail: tile.headline) {
                            context.navigation.open(tile.opens)
                        }
                        .deletable(context.canDelete(by: Calls.jobRemove)) {
                            if tile.isCheck {
                                context.askToDelete(check: tile.id, named: tile.name)
                            } else {
                                context.askToDelete(job: tile.id)
                            }
                        }
                    }
                }
            }
        }
    }
}

/// A row under the cards: the name and the line under it, and a chevron, the
/// whole row pressable.
private struct JobsRowView: View {
    let name: RecordText
    let detail: JobsLine
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    RecordTextView(name, role: .itemTitle)
                    JobsLineView(detail, role: .itemDetail)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Chevron().givesWayToRowDots()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}
