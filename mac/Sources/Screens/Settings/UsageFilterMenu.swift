// Filter over the usage page: a name to find, the folders and the models.
// Each is ticked while it is counted by name, and a press counts on the page
// at once.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The filter's list.
struct UsageFilterMenu: View {
    let read: SetUsageRead
    @Binding var choice: UsageChoice
    let loader: ReadLoader
    let close: () -> Void
    @State private var typed = ""

    var body: some View {
        // The days shown with nothing left out, so every folder and model of
        // them can be picked.
        let params = choice.filterRead
        PageMenu(width: .fitted, close: close) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                TextField(text: $typed, prompt: Text(verbatim: SetUsageWords.find.text)) {
                    Text(verbatim: SetUsageWords.find.text)
                }
                .accessibilityLabel(Text(verbatim: SetUsageWords.find.text))
                .fieldLook()
                .takesTheKeysAsItOpens()
                if let used = loader.state(Calls.usageView, params).answered {
                    rows(
                        usageFilter(
                            used, choice: choice, typed: typed, showsMoney: read.showsMoney))
                }
            }
            .frame(width: 316)
        }
        .holdingRead(Calls.usageView, params, in: loader)
    }

    @ViewBuilder private func rows(_ filter: UsageFilter) -> some View {
        group(SetUsageWords.things, filter.things)
        group(SetUsageWords.folders, filter.folders)
        group(SetUsageWords.models, filter.models)
        if filter.isEmpty {
            Phrase(SetUsageWords.noneFound, .note).padding(Space.blocks)
        }
    }

    @ViewBuilder private func group(_ heading: AppWords, _ rows: [UsageFilterRow]) -> some View {
        if !rows.isEmpty {
            MenuHeading(heading)
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                let press = { choice.toggle(row.thing) }
                Button(action: press) { line(row) }
                    .buttonStyle(.press(.row))
                    .accessibilityAddTraits(row.isOn ? .isSelected : [])
                    .menuChoice(action: press)
            }
        }
    }

    private func line(_ row: UsageFilterRow) -> some View {
        HStack(spacing: Space.blocks) {
            TickBox(isTicked: row.isOn)
            IconView(row.thing.icon, size: .size15).foregroundStyle(Palette.ink3)
            UsageName(row.thing.name, role: .usageName)
                .frame(maxWidth: .infinity, alignment: .leading)
            Phrase(row.amount, .usageAmount).monospacedDigit().fixedSize()
        }
        .padding(.horizontal, Space.blocks)
        .frame(minHeight: 34)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}

extension ReadState<UsageViewReturns> {
    /// The answer, once it came.
    var answered: UsageViewReturns? {
        if case .loaded(let answer) = self { return answer }
        return nil
    }
}
