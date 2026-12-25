// "Used by" on a skill's page and on an account's: the jobs that use it, each
// name opening its job. The page holds the read of the jobs, with
// `holdingJobs`, since a row that draws nothing yet can't.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The jobs' names, one after the other.
struct JobsUsersNames: View {
    let users: [JobsUser]
    let context: ScreenContext

    var body: some View {
        FlowRow(spacing: Space.blocks) {
            ForEach(users) { user in
                JobsRecordLink(name: user.name, opens: .job(user.id), context: context)
            }
        }
    }
}

/// A record's name in a row of a page, which opens the record's own page.
struct JobsRecordLink: View {
    let name: RecordText
    let opens: Route
    let context: ScreenContext

    var body: some View {
        Button {
            context.navigation.open(opens)
        } label: {
            RecordTextView(name, role: .rowLink)
        }
        .buttonStyle(.press(.link))
        .disabled(!context.opens(opens))
    }
}

extension View {
    /// Holds the list of jobs, while a page that names the jobs using
    /// something is on screen.
    func holdingJobs(in loader: ReadLoader) -> some View {
        holdingRead(Calls.jobList, JobListParams(), in: loader)
    }
}

extension TextRole {
    /// A name in a row that opens its page, in the ink of a link.
    static let rowLink = TextRole(.body, Palette.teal, oneLine: true)
}
