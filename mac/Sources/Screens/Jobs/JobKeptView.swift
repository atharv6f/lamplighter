// The page or sheet a job keeps up to date, on the job's own page: it can be
// used, looked up again and put back there, and opened whole.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What a job keeps up to date.
struct JobKeptView: View {
    /// As tall as a page needs for its start to be read. The rest scrolls.
    private static let height: CGFloat = 520

    let kept: JobKeeps
    let context: ScreenContext

    var body: some View {
        switch kept {
        case .gone: Phrase(JobsWords.keptIsGone, .note)
        case .there(let artifact, let whole):
            ArtifactPanel(
                artifact: artifact, comments: ChatComments(ofNoChat: context.source.loader),
                context: context, chat: nil, end: .open { context.navigation.open(whole) }
            )
            .frame(height: Self.height)
            .clipShape(RoundedRectangle(cornerRadius: Radius.large))
            .overlay {
                RoundedRectangle(cornerRadius: Radius.large).strokeBorder(Palette.line)
                    .allowsHitTesting(false)
            }
            // Another artifact starts afresh.
            .id(artifact)
        }
    }
}
