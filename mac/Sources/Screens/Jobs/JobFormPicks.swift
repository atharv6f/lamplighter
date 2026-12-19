// The picks on a job's form and its edit pages: a button that shows what is
// chosen and opens a list of the choices under it. Each is a plain button,
// as the other picks in the app are, so the accessibility audit finds a
// press it can make. A system menu drawn as a button offers none.
//
// The list is drawn over the page, not inside the pick's row, so it lies on
// top of the rows below. A page with picks draws their lists with
// `jobFormPickLists()`.

import Core
import Design
import SwiftUI
import Words

/// A pick of one value from a list of choices.
struct JobFormPick<Value: Sendable & Equatable>: View {
    @Binding var value: Value
    let choices: [JobsChoice<Value>]

    var body: some View {
        JobFormPickButton(label: Text(verbatim: jobsChosen(value, in: choices)?.text ?? "")) {
            close in
            ForEach(Array(choices.enumerated()), id: \.offset) { _, choice in
                MenuEntry(choice.words, mark: choice.value == value ? .chosen : .none) {
                    value = choice.value
                    close()
                }
            }
        }
    }
}

/// A button showing what is chosen, and the list it opens.
struct JobFormPickButton<Entries: View>: View {
    let label: Text
    /// The list's entries, handed what closes the list.
    let entries: (@escaping () -> Void) -> Entries
    @State private var open = false

    /// The pick: what it shows, and the entries of its list.
    init(label: Text, @ViewBuilder entries: @escaping (@escaping () -> Void) -> Entries) {
        self.label = label
        self.entries = entries
    }

    var body: some View {
        Button {
            open.toggle()
        } label: {
            label
        }
        .buttonStyle(.pick)
        .fixedSize()
        .anchorPreference(key: JobFormOpenPick.self, value: .bounds) { place in
            guard open else { return nil }
            let close = { open = false }
            return JobFormOpenList(
                place: place, list: AnyView(PageMenu(close: close) { entries(close) }))
        }
    }
}

/// The list a pick opened, and where the pick is.
struct JobFormOpenList {
    let place: Anchor<CGRect>
    let list: AnyView
}

/// The list of the pick that is open. Opening one pick shows its list only
/// while no pick above it on the page is open.
private struct JobFormOpenPick: PreferenceKey {
    static var defaultValue: JobFormOpenList? { nil }

    static func reduce(value: inout JobFormOpenList?, nextValue: () -> JobFormOpenList?) {
        value = value ?? nextValue()
    }
}

extension View {
    /// Draws the open pick's list over the page, its left edge under the
    /// pick's.
    func jobFormPickLists() -> some View {
        overlayPreferenceValue(JobFormOpenPick.self) { open in
            if let open {
                GeometryReader { proxy in
                    let pick = proxy[open.place]
                    open.list
                        .fixedSize()
                        .offset(x: pick.minX, y: pick.maxY + 6)
                }
            }
        }
    }
}
