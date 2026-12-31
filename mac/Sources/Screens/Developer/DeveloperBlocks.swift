// What the developer's pages share: the way back to Developer, a read's
// answer or the line that it could not be read, and a pick button whose
// list may hold a record's text.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The link back to Developer over a developer's page.
struct DeveloperBack: View {
    let navigation: Navigation

    var body: some View {
        BackLink(DeveloperWords.title) {
            // The page it came from, or Developer anew when this page was
            // opened some other way.
            if navigation.canGoBack {
                navigation.back()
            } else {
                navigation.openTop(.settings(.developer))
            }
        }
    }
}

/// A read's answer drawn by the page, a word while it loads, so a page
/// never sits blank under its picks, and the line that it could not be read
/// with "Try again" when it failed.
struct DeveloperReadView<Value: Sendable, Content: View>: View {
    let state: ReadState<Value>
    let tryAgain: @MainActor () -> Void
    let content: (Value) -> Content

    init(
        _ state: ReadState<Value>, tryAgain: @escaping @MainActor () -> Void,
        @ViewBuilder content: @escaping (Value) -> Content
    ) {
        self.state = state
        self.tryAgain = tryAgain
        self.content = content
    }

    var body: some View {
        switch state {
        // A read not asked yet is asked by a task on this view, so the view
        // must draw something for the task to run.
        case .notAsked, .loading:
            Phrase(DeveloperWords.loading, .note)
        case .loaded(let value):
            content(value)
        case .failed:
            DeveloperCouldNotRead(tryAgain: tryAgain)
        }
    }
}

/// The line in place of what could not be read, with the press that reads
/// it again.
struct DeveloperCouldNotRead: View {
    let tryAgain: @MainActor () -> Void

    var body: some View {
        HStack(spacing: Space.inCard) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, icon: .tryAgain) { tryAgain() }
        }
    }
}

/// A pick button that opens its list in the window, under the button.
struct DeveloperPicker<Label: View, Entries: View>: View {
    let label: Label
    let entries: (@escaping () -> Void) -> Entries
    @State private var open = false

    /// The button with its label, and the list's entries, each handed the
    /// close of the list.
    init(
        @ViewBuilder label: () -> Label,
        @ViewBuilder entries: @escaping (@escaping () -> Void) -> Entries
    ) {
        self.label = label()
        self.entries = entries
    }

    var body: some View {
        Button {
            open.toggle()
        } label: {
            label
        }
        .buttonStyle(.pick)
        .overlay(alignment: .topLeading) {
            if open {
                PageMenu(close: { open = false }) {
                    ScrollView {
                        VStack(alignment: .leading, spacing: Space.inControl) {
                            entries { open = false }
                        }
                    }
                    .frame(maxHeight: 320)
                }
                .fixedSize()
                .offset(y: 42)
            }
        }
        .zIndex(open ? 1 : 0)
    }
}

/// An entry of a developer's pick list, whose words may be a record's text.
struct DeveloperPickEntry<Words: View>: View {
    let chosen: Bool
    let action: () -> Void
    let words: Words

    init(chosen: Bool, action: @escaping () -> Void, @ViewBuilder words: () -> Words) {
        self.chosen = chosen
        self.action = action
        self.words = words()
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                words.frame(maxWidth: .infinity, alignment: .leading)
                if chosen {
                    IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                }
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(chosen ? .isSelected : [])
        .menuChoice(action: action)
    }
}
