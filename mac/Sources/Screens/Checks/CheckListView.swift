// The checks at the foot of the page of jobs. A check has no page: its row
// says the newest of it, and opens the chat it lives in.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Checks", and a row for each.
struct CheckListView: View {
    let checks: [CheckListRow]
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(CheckWords.checks, .checksHead)
            LinedCard {
                ForEach(checks) { CheckListRowView(row: $0, context: context) }
            }
            .dropShadow(.card)
        }
        .padding(.top, Space.related)
    }
}

/// One check's row, pressed anywhere.
private struct CheckListRowView: View {
    let row: CheckListRow
    let context: ScreenContext
    @State private var acts: CheckActs

    init(row: CheckListRow, context: ScreenContext) {
        self.row = row
        self.context = context
        _acts = State(initialValue: CheckActs(job: row.id, acts: context.acts))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Button {
                context.navigation.open(.chat(row.chat))
            } label: {
                HStack(spacing: Space.inCard) {
                    IconView(row.kind.icon, size: .size18).foregroundStyle(Palette.teal)
                    RecordTextView(row.name, role: .checkName)
                        .lineLimit(1)
                        .frame(width: 190, alignment: .leading)
                    JobsLineView(row.line, role: .checkSays)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if row.needsYou {
                        HStack(spacing: Space.related) {
                            Dot(.needs, size: .size7)
                            Phrase(NeedsYouWords.needsYou, .jobsNeedsYou)
                        }
                        .fixedSize()
                        .givesWayToRowDots()
                    }
                }
                .padding(Space.inCard)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            .disabled(!context.opens(.chat(row.chat)))
            .modifier(CheckMenu(row: row, acts: acts, context: context))
            CheckActsAfter(acts: acts, zone: context.zone).padding(.horizontal, Space.inCard)
        }
        .onDisappear { acts.leave() }
    }
}

/// The row's menu: stop it for now or have it look again, and delete it. The
/// reader has none.
private struct CheckMenu: ViewModifier {
    let row: CheckListRow
    let acts: CheckActs
    let context: ScreenContext

    func body(content: Content) -> some View {
        if context.canDelete(by: Calls.jobRemove) {
            content.rowMenu(DeletingWords.more, inset: Space.inCard) {
                Button(CheckWords.turn(row.power).text) {
                    Task { await acts.turn(on: !row.power.isOn) }
                }
                .disabled(!acts.takesPress)
                DeleteEntry { context.askToDelete(check: row.id, named: row.name) }
            }
        } else {
            content
        }
    }
}

extension WatchKind {
    /// The mark of what a check looks at.
    fileprivate var icon: Icon {
        switch self {
        case .email: .mail
        case .web: .web
        default: .clock
        }
    }
}

extension TextRole {
    /// Over the list, as over a part of a page.
    fileprivate static let checksHead = TextRole(.title, Palette.ink, heading: true)
    /// A check's name.
    fileprivate static let checkName = TextRole(.body.semibold, Palette.ink3)
    /// The newest a check said.
    fileprivate static let checkSays = TextRole(.title, Palette.ink)
}
