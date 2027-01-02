// What the question before chats are deleted says of them: that they come back for
// 30 days, and that the checks in them stop.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "You can bring it back for 30 days." and "Its check stops too."
struct ChatsGoLines: View {
    let consequence: AppWords
    let chats: [SessionId]
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        // The first line holds the read, so a chat with no check has no gap for one.
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(consequence, .askWhy)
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
