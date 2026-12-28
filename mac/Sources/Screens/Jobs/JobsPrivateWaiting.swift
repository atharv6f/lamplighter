// The home page's quiet line while the model for private work does not answer and
// another model does the rest: the private job due next will not run unless
// the model is back by then. The jobs are read only while the model is down.

import Core
import Design
import LinkRecords
import SwiftUI

/// The quiet line, drawn only while private work waits for its model and the
/// rest goes on.
struct JobsPrivateWaiting: View {
    let context: ScreenContext

    static let line = PartViewLine(line: JobsRoutes.privateWaitingPart) { context in
        AnyView(JobsPrivateWaiting(context: context))
    }

    var body: some View {
        if let down = context.source.loader.modelDown, case .privateWaits = down.work {
            JobsPrivateWaitingLine(context: context)
        }
    }
}

/// The line, from the jobs' read.
private struct JobsPrivateWaitingLine: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        // A stack with nothing in it is still there to ask for the read; a
        // group with nothing in it isn't.
        ZStack {
            if case .loaded(let answer) = loader.state(Calls.jobList, JobListParams()),
                let line = jobsPrivateWaiting(answer.jobs, now: context.now(), zone: context.zone)
            {
                JobsLineView(line, role: .note)
                    .multilineTextAlignment(.center)
            }
        }
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
    }
}
