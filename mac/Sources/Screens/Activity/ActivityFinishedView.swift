// What finished, folded under what can wait: the chats that got their
// answer, a line for the jobs' runs, and one more day at a press.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What finished since yesterday, or further back once the owner asks.
struct ActivityFinishedView: View {
    let context: ScreenContext
    /// How many days before today are read.
    @State private var earlier = 1

    var body: some View {
        let now = context.now()
        let loader = context.source.loader
        let days = activityFinishedDays(earlier, now: now, in: context.zone)
        let finished = activityFinished(
            days.map { loader.state(Calls.activityBoard, ActivityBoardParams(day: $0)) },
            store: context.source.store, now: now, zone: context.zone)
        ActivityFold(
            title: ActivityWords.finished, count: count(finished),
            detail: earlier == 1
                ? ActivityWords.sinceYesterday : ActivityWords.sinceDays(earlier + 1),
            open: context.local["activity.finished"] == .bool(true)
        ) {
            switch finished {
            case .loading: EmptyView()
            case .failed:
                ActivityCouldNotRead {
                    Task {
                        for day in days {
                            await loader.tryAgain(
                                Calls.activityBoard, ActivityBoardParams(day: day))
                        }
                    }
                }
            case .finished(let chats, let jobRuns): rows(chats, jobRuns: jobRuns)
            }
        }
        .background {
            // Each day is one read, held while the page is shown.
            ForEach(days, id: \.self) { day in
                Color.clear.holdingRead(
                    Calls.activityBoard, ActivityBoardParams(day: day), in: loader)
            }
        }
    }

    private func count(_ finished: ActivityFinished) -> Int? {
        guard case .finished(let chats, let jobRuns) = finished else { return nil }
        return chats.count + jobRuns
    }

    private func rows(_ chats: [ActivityFinishedChat], jobRuns: Int) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ForEach(chats, id: \.session) { chat in
                Button {
                    context.navigation.open(.chat(chat.session))
                } label: {
                    HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
                        JobsLineView(chat.name, role: .activitySmallTitle)
                            .lineLimit(1).truncationMode(.tail)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        Phrase(chat.when, .activityFrom)
                    }
                    .padding(.vertical, Space.inControl)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.press(.row))
            }
            if jobRuns > 0 {
                HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
                    Phrase(ActivityWords.jobRuns(jobRuns), .activitySmallTitle)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    TextLink(ActivityWords.whatJobsFound) { context.navigation.open(.jobs) }
                }
                .padding(.vertical, Space.inControl)
            }
            TextLink(ActivityWords.showEarlier) { earlier += 1 }
                .padding(.vertical, Space.inControl)
        }
    }
}
