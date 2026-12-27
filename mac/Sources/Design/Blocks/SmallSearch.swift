// The small search field beside a page's title, which narrows the page's own
// list as the owner types. The search of every chat has a page of its own.

import SwiftUI
import Words

/// A small field that narrows a page's list.
public struct SmallSearch: View {
    let name: AppWords
    let empty: AppWords
    @Binding var text: String

    /// The field, called `name` by VoiceOver, with `empty` in it while nothing
    /// is typed.
    public init(_ name: AppWords, empty: AppWords, text: Binding<String>) {
        self.name = name
        self.empty = empty
        _text = text
    }

    /// The field after its mark, as tall as the choices that stand beside it.
    public var body: some View {
        HStack(spacing: Space.related) {
            IconView(.search, size: .size14).foregroundStyle(Palette.ink3)
            TextField(text: $text, prompt: Text(verbatim: "")) {
                Text(verbatim: name.text)
            }
            .textFieldStyle(.plain)
            .textStyle(.body)
            .foregroundStyle(Palette.ink)
            // A plain field on the Mac does not take its name from the label
            // view; VoiceOver and the UI test find it by this one.
            .accessibilityLabel(Text(verbatim: name.text))
            .overlay(alignment: .leading) {
                if text.isEmpty { emptyWords }
            }
        }
        .padding(.horizontal, Space.blocks)
        .frame(width: 150)
        .frame(minHeight: 40)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
        .modifier(FocusRing())
        // Escape shows the whole list again.
        .onExitCommand { text = "" }
    }

    private var emptyWords: some View {
        Text(verbatim: empty.text)
            .textStyle(.body)
            .foregroundStyle(Palette.ink3)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}
