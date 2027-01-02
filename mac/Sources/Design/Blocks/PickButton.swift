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
    /// pick's, or over the pick where the page ends before the list would.
    public func pickLists() -> some View {
        overlayPreferenceValue(OpenPick.self) { open in
            if let open {
                GeometryReader { proxy in
                    BesideThePick(pick: proxy[open.place]) { open.list }
                }
            }
        }
    }
}

/// Puts a pick's list where all of it can be seen.
private struct BesideThePick: Layout {
    let pick: CGRect

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        proposal.replacingUnspecifiedDimensions()
    }

    func placeSubviews(
        in page: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) {
        for list in subviews {
            let size = list.sizeThatFits(.unspecified)
            let place = placeOfList(size, beside: pick, on: page.size)
            list.place(
                at: CGPoint(x: page.minX + place.x, y: page.minY + place.y),
                proposal: ProposedViewSize(size))
        }
    }
}

/// Where a list of this size opens beside its pick: under it, or over it when the
/// page ends first and there is room above.
func placeOfList(_ list: CGSize, beside pick: CGRect, on page: CGSize) -> CGPoint {
    let gap: CGFloat = 6
    let under = pick.maxY + gap
    let over = pick.minY - gap - list.height
    let left = max(0, min(pick.minX, page.width - list.width))
    return CGPoint(x: left, y: under + list.height <= page.height || over < 0 ? under : over)
}
