// In the question before chats are deleted: that the checks in them stop.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Its check stops too."
struct ChecksStopLine: View {
    let chats: [SessionId]
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        // A stack holds the read, since a line with nothing to say is no view.
        VStack(alignment: .leading, spacing: 0) {
            if let stop = checksStop(
                with: chats, in: loader.state(Calls.jobList, JobListParams()),
                now: context.now(), zone: context.zone)
            {
                Phrase(stop, .askWhy)
            }
        }
        .holdingJobs(in: loader)
    }
}
