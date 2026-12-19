// What every page of the skills area draws while its reads are not in:
// nothing while they are on their way, and the failure with "Try again" when
// one failed. Once they are in, the page's own parts.

import Core
import Design
import SwiftUI
import Words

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
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
        }
    }
}

/// The way back to a page of the area: the page it came from, or that page
/// anew when this one was opened some other way.
struct SkillsBack: View {
    let words: AppWords
    let route: Route
    let navigation: Navigation

    var body: some View {
        BackLink(words) {
            if navigation.canGoBack {
                navigation.back()
            } else {
                navigation.open(route)
            }
        }
    }
}

/// What a change is to, then what it changes: "A skill: release-notes".
struct SkillsTargetTitle: View {
    let kind: ShownValue
    let target: PlainName
    let role: TextRole

    var body: some View {
        HStack(spacing: 0) {
            ShownValueView(kind, role: role)
            Phrase(": ", role)
            SkillsTargetName(target, role: role)
        }
    }
}

/// What a change is to: the app's words for a tool of its own, or else the
/// record's own text.
struct SkillsTargetName: View {
    let target: PlainName
    let role: TextRole

    init(_ target: PlainName, role: TextRole) {
        self.target = target
        self.role = role
    }

    var body: some View {
        switch target {
        case .words(let words): Phrase(words, role)
        case .named(let name): RecordTextView(name, role: role)
        }
    }
}

/// An outcome: its dot and its word. A word the app does not know is the
/// record's own text beside the dot.
struct SkillsOutcome: View {
    let value: ShownValue
    let dot: DotKind

    /// The outcome of a change or of its evidence. A promotion that waits
    /// for the owner has the dot of what needs them.
    init(_ value: ShownValue, verdict: SkillsVerdict, waitsForYou: Bool = false) {
        self.value = value
        dot =
            if waitsForYou {
                .needs
            } else {
                switch verdict {
                case .passed: .pass
                case .failed: .fail
                case .unclear: .idle
                }
            }
    }

    var body: some View {
        HStack(spacing: Space.related) {
            Dot(dot)
            ShownValueView(value, role: .result)
        }
    }
}

/// One line of a text compared with another: its sign, then the line as the
/// record holds it.
struct SkillsChangeLine: View {
    let line: SkillsLine

    var body: some View {
        ChangeLine(kind) {
            MarkedTextView(line.text, role: .exact, outsideLabel: ShellWords.fromOutside)
        }
    }

    private var kind: ChangeKind {
        switch line.mark {
        case .same: .kept
        case .added: .added
        case .removed: .removed
        }
    }
}
