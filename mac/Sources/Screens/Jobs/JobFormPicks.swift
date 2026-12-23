// The picks on a job's form and its edit pages: each shows what is chosen
// and opens the list of its choices.

import Core
import Design
import SwiftUI
import Words

/// A pick of one value from a list of choices, called `name`.
struct JobFormPick<Value: Sendable & Equatable>: View {
    let name: AppWords
    @Binding var value: Value
    let choices: [JobsChoice<Value>]

    var body: some View {
        let chosen = jobsChosen(value, in: choices)?.text ?? ""
        PickButton(name, chosen: chosen) {
            Text(verbatim: chosen)
        } entries: { close in
            ForEach(Array(choices.enumerated()), id: \.offset) { _, choice in
                MenuEntry(choice.words, mark: choice.value == value ? .chosen : .none) {
                    value = choice.value
                    close()
                }
            }
        }
    }
}
