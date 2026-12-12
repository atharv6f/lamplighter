// What every page of the skills area draws while its reads are not in:
// nothing while they are on their way, and the failure with "Try again" when
// one failed. Once they are in, the page's own parts.

import Core
import Design
import SwiftUI

/// A page's parts once its reads are in, or what stands in for them.
struct SkillsShown<Shown: Sendable & Equatable, Content: View>: View {
    let read: SkillsRead<Shown>
    let tryAgain: () -> Void
    @ViewBuilder let content: (Shown) -> Content

    var body: some View {
        switch read {
        case .loading: EmptyView()
        case .failed: SkillsReadFailed(tryAgain: tryAgain)
        case .shown(let shown): content(shown)
        }
    }
}

/// A read that failed, and the link that asks again.
struct SkillsReadFailed: View {
    let tryAgain: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, action: tryAgain)
        }
    }
}
