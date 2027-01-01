// A check on the card that asks for it: one sentence whose coloured words can be
// pressed, the lines under it, and how often it would have told the owner last
// month. A pressed word opens a field in the card, and what is written there goes
// as a message, so the check comes back changed on a new card.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The check in words. Without `change` its words can't be pressed.
struct CheckPlanView: View {
    let plan: CheckPlan
    /// Sends the owner's message that asks for a change.
    let change: ((String) -> Void)?
    @State private var open: CheckWord?

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            FlowRow(spacing: 0, lineSpacing: Space.inControl) {
                ForEach(Array(plan.sentence.enumerated()), id: \.offset) { _, together in
                    HStack(spacing: 0) {
                        ForEach(Array(together.enumerated()), id: \.offset) { place, part in
                            drawn(part, in: .sentence, before: place < together.count - 1)
                        }
                    }
                }
            }
            .accessibilityElement(children: .contain)
            if !plan.rows.isEmpty || plan.lastMonth != nil { lines }
            if let open, let change {
                CheckWordField(word: open, close: { self.open = nil }, change: change)
                    .id(open)
            }
        }
    }

    private var lines: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Rectangle().fill(Palette.line).frame(height: 1)
            ForEach(Array(plan.rows.enumerated()), id: \.offset) { _, row in
                line {
                    RecordTextView(row.label, role: .itemTitle)
                } value: {
                    drawn(row.value, in: .line, before: true)
                }
            }
            if let count = plan.lastMonth {
                line {
                    Phrase(CheckWords.lastMonth, .itemTitle)
                } value: {
                    Phrase(count, CheckTextPlace.line.role)
                }
            }
        }
    }

    /// What a line is about, all as wide, then what holds for it.
    private func line(
        @ViewBuilder label: () -> some View, @ViewBuilder value: () -> some View
    ) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            label().frame(width: 150, alignment: .leading)
            value().frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    /// A part, with the space after it unless another follows with none.
    @ViewBuilder
    private func drawn(
        _ part: CheckSentencePart, in place: CheckTextPlace, before another: Bool
    ) -> some View {
        switch part {
        case .plain(let words):
            Text(RecordTextView.drawn(words) + AttributedString(another ? "" : "\u{00A0}"))
                .role(place.role)
        case .word(let word):
            CheckWordPress(
                word: word, role: place.wordRole, isOpen: open == word, press: press(word)
            )
            .padding(.trailing, another ? 0 : Space.inControl)
        }
    }

    private func press(_ word: CheckWord) -> (() -> Void)? {
        guard change != nil else { return nil }
        return { open = open == word ? nil : word }
    }
}

/// Where on the card a part stands, for how large it is.
private enum CheckTextPlace {
    case sentence, line

    // The sentence is set as the reply above the card is, so that the card's title
    // stands out from it.
    var role: TextRole {
        switch self {
        case .sentence: TextRole(.reading, Palette.ink)
        case .line: TextRole(.body, Palette.ink)
        }
    }

    /// For words that can be pressed.
    var wordRole: TextRole {
        switch self {
        case .sentence: TextRole(.reading, Palette.teal)
        case .line: TextRole(.body, Palette.teal)
        }
    }
}

/// Words of the check that open a field when pressed.
private struct CheckWordPress: View {
    let word: CheckWord
    let role: TextRole
    let isOpen: Bool
    let press: (() -> Void)?

    var body: some View {
        Button {
            press?()
        } label: {
            Text(RecordTextView.drawn(word.text))
                .role(role)
                .padding(.horizontal, Space.inControl)
                .background(
                    RoundedRectangle(cornerRadius: Radius.small)
                        .fill(Palette.ownTile)
                        .strokeBorder(isOpen ? Palette.teal : .clear))
        }
        .buttonStyle(.press(.card(radius: Radius.small)))
        .disabled(press == nil)
        .help(word.address.map { Text(RecordTextView.drawn($0)) } ?? Text(verbatim: ""))
    }
}

/// The field for other words in the place of the ones pressed.
private struct CheckWordField: View {
    let word: CheckWord
    let close: () -> Void
    let change: (String) -> Void
    @State private var typed = ""
    @FocusState private var hasKeyboard: Bool

    var body: some View {
        let name = JobsLineView.drawn(
            JobsLine(CheckWords.insteadOf) + JobsLine([.record(word.text)]))
        VStack(alignment: .leading, spacing: Space.related) {
            Text(name).role(.askWhy)
            if let address = word.address {
                HStack(spacing: 0) {
                    Phrase(CheckWords.address, .note)
                    RecordTextView(address, role: .note)
                }
            }
            HStack(spacing: Space.related) {
                TextField(text: $typed, prompt: Text(verbatim: "")) { Text(name) }
                    .focused($hasKeyboard)
                    .fieldLook()
                    .onSubmit(save)
                Button(CheckWords.cancel.text, action: close)
                    .buttonStyle(.canvas(.soft, height: .small))
                Button(CheckWords.save.text, action: save)
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(word.message(asking: typed) == nil)
            }
        }
        .takesTheKeyboard($hasKeyboard)
        .onExitCommand(perform: close)
    }

    private func save() {
        guard let message = word.message(asking: typed) else { return }
        change(message)
        close()
    }
}
