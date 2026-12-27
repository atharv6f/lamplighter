// The home page's quiet line while the model on this Mac does not answer and
// the paid model does the rest: the job due next that is kept on this
// Mac will not run unless the model is back by then. The jobs are read only while the model is down.

import Core
import Design
import LinkRecords
import SwiftUI

/// The quiet line, drawn only while the model on this Mac is down and is
/// not the only one.
struct JobsWaitingForThisMac: View {
    let context: ScreenContext

    static let line = PartViewLine(line: JobsRoutes.waitingPart) { context in
        AnyView(JobsWaitingForThisMac(context: context))
    }

    var body: some View {
        if let down = context.source.loader.modelDown, !down.onlyModel {
            JobsWaitingLine(context: context)
        }
    }
}

/// The line, from the jobs' read.
private struct JobsWaitingLine: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        // A stack with nothing in it is still there to ask for the read; a
        // group with nothing in it isn't.
        ZStack {
            if case .loaded(let answer) = loader.state(Calls.jobList, JobListParams()),
                let line = jobsWaitingForThisMac(
                    answer.jobs, now: context.now(), zone: context.zone)
            {
                JobsLineView(line, role: .note)
                    .multilineTextAlignment(.center)
            }
        }
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
    }
}
