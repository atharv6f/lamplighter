// What Lamplighter may do in an account, in two cards: what it looks up and
// what it changes. Each row says what it does with its answer at its right,
// and opens to the tools behind it, in their server's own words.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The two cards of an account's tools, with what cannot be done there.
struct AccountToolsView: View {
    let tools: AccountTools
    let limit: AppWords?
    /// The answer a row shows, and what picking another does.
    let answer: (ToolLine) -> AccountAnswer
    let pick: @MainActor (AccountAnswer, ToolLine) -> Void

    var body: some View {
        if tools.lines.isEmpty {
            Phrase(AccountWords.noTools, .note)
        }
        if !tools.lookUps.isEmpty {
            LabelledPart(AccountWords.lookUps) { card(tools.lookUps) }
        }
        if !tools.changes.isEmpty {
            LabelledPart(AccountWords.changes) { card(tools.changes) }
        }
        if let limit { AccountFoot(limit, icon: .lock) }
    }

    private func card(_ lines: [ToolLine]) -> some View {
        LinedCard {
            ForEach(lines) { line in
                ToolLineView(line: line, answer: answer(line)) { pick($0, line) }
            }
        }
    }
}

/// One thing Lamplighter may do, with its answer.
struct ToolLineView: View {
    let line: ToolLine
    let answer: AccountAnswer
    let pick: @MainActor (AccountAnswer) -> Void
    @State private var isOpen = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            TileRow {
                Tile(icon)
            } title: {
                MemoryLineText([plainNamePiece(line.title)], role: .itemTitle)
            } detail: {
                if let detail = line.detail { Phrase(detail, .itemDetail) }
            } trailing: {
                HStack(spacing: Space.inCard) {
                    // A row with one tool that this app knows says all there
                    // is to say.
                    if line.tools.count > 1 || line.icon == nil {
                        OpensMore(moreWords, isOpen: $isOpen)
                    }
                    AnswerPicker(line: line, answer: answer, pick: pick)
                }
            }
            if isOpen { ServersWords(tools: line.tools) }
        }
    }

    private var moreWords: AppWords {
        line.icon == nil ? AccountWords.details : AccountWords.tools(line.tools.count)
    }

    private var icon: Icon {
        switch line.icon {
        case .look: .look
        case .write: .edit
        case .star: .star
        case .add: .plus
        case .send: .sendOut
        case .code: .code
        case nil: .other
        }
    }
}

/// Words that open more under a row, with an arrow that says which way.
struct OpensMore: View {
    let words: AppWords
    @Binding var isOpen: Bool

    init(_ words: AppWords, isOpen: Binding<Bool>) {
        self.words = words
        _isOpen = isOpen
    }

    var body: some View {
        Button {
            isOpen.toggle()
        } label: {
            HStack(spacing: Space.inControl) {
                Phrase(words, .said)
                IconView(.down, size: .size12)
                    .rotationEffect(.degrees(isOpen ? 180 : 0))
            }
            .foregroundStyle(Palette.ink3)
        }
        .buttonStyle(.press(.link))
        .accessibilityAddTraits(isOpen ? .isSelected : [])
    }
}

/// Allow, Ask or Never, for something Lamplighter may do.
struct AnswerPicker: View {
    let line: ToolLine
    let answer: AccountAnswer
    let pick: @MainActor (AccountAnswer) -> Void

    var body: some View {
        SettingsPicker(
            shown: AccountChoices.answer.shown(answer),
            choices: line.choices.compactMap { choice in
                AccountChoices.answer.words[choice].map { (value: choice, words: $0) }
            },
            chosen: answer, spoken: MemoryLineText.drawn(spoken), role: .said, pick: pick
        )
    }

    /// "Read your email: Allow". The answer alone would leave out what it is for.
    private var spoken: [MemoryPiece] {
        let words = AccountChoices.answer.words[answer]
        return [plainNamePiece(line.title)] + (words.map { [.words(": " + $0)] } ?? [])
    }
}

/// The tools behind a row, each with its server's own words, which come from
/// outside and are boxed as such.
private struct ServersWords: View {
    let tools: [ToolRow]

    var body: some View {
        OutsideBox(from: ConnectionsWords.serversDescription) {
            ForEach(tools) { tool in
                VStack(alignment: .leading, spacing: Space.inControl) {
                    MemoryLineText([plainNamePiece(tool.shown)], role: .itemTitle)
                    MarkedTextView(inBox: tool.words, role: .itemDetail)
                }
            }
        }
        .padding(.horizontal, Space.inCard)
        .padding(.bottom, Space.inCard)
    }
}

/// A plain name as a piece of a line: the app's own words, or a name read as
/// words in the plain look.
func plainNamePiece(_ name: PlainName) -> MemoryPiece {
    switch name {
    case .words(let words): .words(words)
    case .named(let name): .record(name)
    }
}
