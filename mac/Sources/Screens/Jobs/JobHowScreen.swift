// "How it works": what a job does, what the owner told it since, what it reads and
// sends, and when and on what it runs. A line they told it goes with one press and
// comes back with one. The box at the foot tells it more, and the answer stands over
// it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page "How it works" of one job.
struct JobHowScreen: View {
    let context: ScreenContext
    let job: JobId
    @State private var untelling: JobUntelling
    @State private var chat: PageChatStart

    /// The route's view line. Another job gets a page of its own.
    static let line = ViewLine(route: .jobHow) { route, _, context in
        guard case .jobHow(let job) = route else { return AnyView(EmptyView()) }
        return AnyView(
            JobHowScreen(context: context, job: job)
                .id([AnyHashable(job), AnyHashable(ObjectIdentifier(context.source))]))
    }

    init(context: ScreenContext, job: JobId) {
        self.context = context
        self.job = job
        let source = context.source, acts = context.acts
        _untelling = State(initialValue: JobUntelling(job: job, acts: acts))
        _chat = State(
            initialValue: PageChatStart(
                on: .job(job), acts: acts, navigation: context.navigation,
                answersHere: { OpenChat(session: $0, source: source, acts: acts) }))
    }

    var body: some View {
        let loader = context.source.loader
        let read = JobGetParams(job: job)
        Group {
            switch loader.state(Calls.jobGet, read) {
            case .notAsked, .loading: PlainPage { EmptyView() }
            case .failed(let failure):
                PlainPage {
                    JobsReadFailedView(failure) {
                        Task { await loader.tryAgain(Calls.jobGet, read) }
                    }
                }
            case .loaded(let answer):
                page(
                    jobHow(
                        answer.job, accounts: loader.ownersAccounts, models: loader.ownersModels,
                        zone: context.zone))
            }
        }
        .holdingRead(Calls.jobGet, read, in: loader)
        .holdingAccounts(in: loader)
        .holdingModels(in: loader)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            untelling.leave()
            chat.leave()
        }
    }

    private func page(_ how: JobHow) -> some View {
        PlacePage(
            JobHowWords.title,
            back: {
                JobsBackLink(JobsLine([.record(how.name)])) { context.navigation.back() }
            },
            foot: {
                JobChangedLine(
                    done: untelling.mayUndo ? JobHowWords.removed : nil, mayUndo: true
                ) {
                    Task { await untelling.undo() }
                } wasRead: {
                    untelling.removedWasRead()
                }
                after
                PageChatStartBox(JobsWords.askOrTell, start: chat, context: context)
            }
        ) {
            SettingsGroup(JobHowWords.does) {
                SettingsRow {
                    MarkedTextView(
                        how.does, role: .settingName, outsideLabel: JobsWords.fromOutside)
                }
            }
            told(how)
            rows(JobHowWords.reads, how.reads)
            if how.sends.isEmpty {
                SettingsGroup(JobHowWords.sends) { SettingsRow(JobHowWords.onlyToYou) }
            } else {
                rows(JobHowWords.sends, how.sends)
            }
            rows(JobHowWords.runs, how.runs)
        }
        .onChange(of: how.jobHash) { _, mark in untelling.jobIs(mark) }
    }

    @ViewBuilder private var after: some View {
        if let taking = untelling.taking { PageActAfter(control: taking, pressAgain: nil) }
        if let telling = untelling.telling { PageActAfter(control: telling, pressAgain: nil) }
    }

    private func told(_ how: JobHow) -> some View {
        SettingsGroup(JobHowWords.told) {
            if how.toldSince.isEmpty { SettingsRow(JobHowWords.nothingYet) }
            ForEach(how.toldSince) { line in
                SettingsRow {
                    MarkedTextView(
                        line.text, role: .settingName, outsideLabel: JobsWords.fromOutside)
                } control: {
                    if untelling.taking != nil {
                        IconButton(.close, JobHowWords.remove, size: .small) {
                            Task { await untelling.take(line, shown: how.jobHash) }
                        }
                        .disabled(!untelling.mayTake)
                    }
                }
            }
        }
    }

    private func rows(_ label: AppWords, _ rows: [JobHowRow]) -> some View {
        SettingsGroup(label) {
            ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                if let route = row.opens, context.opens(route) {
                    SettingsLinkRow {
                        JobsLineView(row.title, role: .settingName)
                    } control: {
                        detail(row)
                    } action: {
                        context.navigation.open(route)
                    }
                } else {
                    SettingsRow {
                        JobsLineView(row.title, role: .settingName)
                    } control: {
                        detail(row)
                    }
                }
            }
        }
    }

    @ViewBuilder private func detail(_ row: JobHowRow) -> some View {
        if let detail = row.detail {
            JobsLineView(detail, role: .itemDetail).multilineTextAlignment(.trailing)
        }
    }
}
