// Setting up a job from the home page: "New job" among the starts under the
// composer chooses it, as "New job" on the page of jobs does. The page keeps its
// composer and only asks what the job should look after: a job is set up in a
// chat, which does it once and then asks whether to keep it going.

import Core
import Design
import SwiftUI
import Words

/// "New job", among the home page's starts.
struct JobsSetUpStart: View {
    @Environment(\.homeStartState) private var start

    static let line = PartViewLine(line: JobsRoutes.setUpStartPart) { _ in
        AnyView(JobsSetUpStart())
    }

    var body: some View {
        if let start {
            Button(JobsWords.newJob.text) { start.choose(JobsRoutes.setUpStart) }
                .buttonStyle(.canvas(.line, height: .small))
        }
    }
}
