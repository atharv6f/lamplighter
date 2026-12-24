// A pick: a button that shows what is chosen and opens a list of the
// choices under it. It is a plain button, as the other picks in the app
// are, so the accessibility audit finds a press it can make. A system menu
// drawn as a button offers none.
//
// The list is drawn over the page, not inside the pick's row, so it lies on
// top of the rows below. A page with picks draws their lists with
// `pickLists()`.

import SwiftUI
import Words

/// A button showing what is chosen, and the list it opens.
public struct PickButton<Shown: View, Entries: View>: View {
    let name: AppWords
    let chosen: String
    let shown: Shown
    /// The list's entries, handed what closes the list.
    let entries: (@escaping () -> Void) -> Entries
    @State private var open = false

    /// The pick called `name`, showing `shown` for what is `chosen`, and the
    /// entries of its list. VoiceOver says the name, then what is chosen: a
    /// choice alone, such as "$1.00", does not say what it is a choice of.
    public init(
        _ name: AppWords, chosen: String, @ViewBuilder shown: () -> Shown,
        @ViewBuilder entries: @escaping (@escaping () -> Void) -> Entries
    ) {
        self.name = name
        self.chosen = chosen
        self.shown = shown()
        self.entries = entries
    }

    /// The button, with its list kept for the page to draw while it is open.
    public var body: some View {
        Button {
            open.toggle()
        } label: {
            shown
        }
        .buttonStyle(.pick)
        .fixedSize()
        .accessibilityLabel(Text(verbatim: name.text))
        .accessibilityValue(Text(verbatim: chosen))
        .anchorPreference(key: OpenPick.self, value: .bounds) { place in
            guard open else { return nil }
            let close = { open = false }
            return OpenPickList(
                place: place, list: AnyView(PageMenu(close: close) { entries(close) }))
        }
    }
}

/// The list a pick opened, and where the pick is.
struct OpenPickList {
    let place: Anchor<CGRect>
    let list: AnyView
}

/// The list of the pick that is open. Opening one pick shows its list only
/// while no pick above it on the page is open.
private struct OpenPick: PreferenceKey {
    static var defaultValue: OpenPickList? { nil }

    static func reduce(value: inout OpenPickList?, nextValue: () -> OpenPickList?) {
        value = value ?? nextValue()
    }
}

extension View {
    /// Draws the open pick's list over the page, its left edge under the
    /// pick's.
    public func pickLists() -> some View {
        overlayPreferenceValue(OpenPick.self) { open in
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
