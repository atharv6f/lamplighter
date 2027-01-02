// What the page of jobs and a job's own page say while everything is paused.

import Core
import Design
import SwiftUI
import Words

/// While everything is paused: that no job runs, and the way on.
struct JobsPausedNotice: View {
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
