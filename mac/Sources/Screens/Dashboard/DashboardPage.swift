// The dashboard: one page with a switch between the latest from the jobs, the
// skills to look at and the facts to look at. Nobody has to come here: what
// needs the owner is on "Activity".

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The dashboard, in one of its views.
struct DashboardPage: View {
    let view: DashboardView
    let context: ScreenContext

    var body: some View {
        PlacePage(
            DashboardWords.title,
            action: {
                Segments(
                    DashboardWords.views,
                    choices: DashboardView.allCases.map { ($0, DashboardWords.name(of: $0)) },
                    picked: view
                ) { context.navigation.openTop(.dashboard($0)) }
                .fixedSize()
            }
        ) {
            switch view {
            case .jobs: DashboardJobsView(context: context)
            case .skills: DashboardSkillsView(context: context)
            case .memory: DashboardMemoryView(context: context)
            }
        }
    }
}

/// The link on a place's page that opens the dashboard at that place's view.
struct DashboardLink: View {
    let view: DashboardView
    let context: ScreenContext

    var body: some View {
        if context.opens(.dashboard(view)) {
            TextLink(DashboardWords.title) { context.navigation.open(.dashboard(view)) }
        }
    }
}

/// A part of the page under its heading.
struct DashboardPart<Content: View>: View {
    let heading: AppWords
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(heading, .dashboardHeading)
            content
        }
    }
}

/// The rows of what was used last, or that there are none.
struct DashboardLately: View {
    let heading: AppWords
    let uses: [DashboardUse]
    let context: ScreenContext

    var body: some View {
        DashboardPart(heading: heading) {
            if uses.isEmpty {
                Phrase(DashboardWords.noneUsed, .note)
            } else {
                RowList {
                    ForEach(uses) { use in
                        DashboardUseRow(use: use, context: context)
                    }
                }
                .rowsOnWhiteSheet()
            }
        }
    }
}

/// What was used, which opens it, then the chat that used it and the day.
private struct DashboardUseRow: View {
    let use: DashboardUse
    let context: ScreenContext

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
            Button(action: { context.navigation.open(use.opens) }) {
                switch use.what {
                case .skill(let name): RecordTextView(name, role: .dashboardThing)
                case .fact(let text):
                    MarkedTextView(
                        inRow: text, role: .dashboardThing, outsideLabel: ShellWords.fromOutside)
                }
            }
            .buttonStyle(.press(.link))
            .disabled(!context.opens(use.opens))
            .frame(maxWidth: .infinity, alignment: .leading)
            if let chat = use.chat {
                Button(action: { context.navigation.open(.chat(use.session)) }) {
                    ChatsInOrderChatName(name: chat, role: .dashboardChat)
                }
                .buttonStyle(.press(.link))
                .disabled(!context.opens(.chat(use.session)))
                .frame(maxWidth: 220, alignment: .trailing)
            }
            Phrase(use.day, .dashboardDay).frame(width: 96, alignment: .trailing)
        }
    }
}

extension TextRole {
    /// The heading of a part.
    static let dashboardHeading = TextRole(.title, Palette.ink, heading: true)
    /// What a job last found, the biggest words on its tile.
    static let dashboardFound = TextRole(.brand, Palette.ink)
    /// A skill's name, or a fact.
    static let dashboardThing = TextRole(.body, Palette.ink)
    /// The chat that used it.
    static let dashboardChat = TextRole(.body, Palette.ink2, oneLine: true)
    /// The day of it.
    static let dashboardDay = TextRole(.small, Palette.ink3, oneLine: true)
}
