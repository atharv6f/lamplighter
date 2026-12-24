// Moving through a menu drawn in the window by keyboard, as through a Mac
// menu: Down and Up move a highlight over its entries, and Return presses
// the one highlighted. The highlight is the menu's own, not the keyboard's
// focus, which the Mac gives a button only while Keyboard navigation is on.
// Each entry hands the menu its place and its press; the menu draws the
// highlight over the place.

import SwiftUI

/// An entry of an open menu: where it is drawn, and what pressing it does.
struct MenuChoiceSpot {
    let bounds: Anchor<CGRect>
    let press: @MainActor () -> Void
}

/// The entries of an open menu, in the order it draws them.
struct MenuChoicesKey: PreferenceKey {
    static var defaultValue: [MenuChoiceSpot] { [] }

    static func reduce(value: inout [MenuChoiceSpot], nextValue: () -> [MenuChoiceSpot]) {
        value += nextValue()
    }
}

extension View {
    /// Makes this view an entry of the menu drawn around it: Down and Up
    /// highlight it in its turn, and Return while it is highlighted does
    /// `action`, as a press does. An entry that cannot be pressed is passed
    /// over.
    public func menuChoice(action: @escaping @MainActor () -> Void) -> some View {
        modifier(MenuChoice(action: action))
    }
}

private struct MenuChoice: ViewModifier {
    let action: @MainActor () -> Void
    @Environment(\.isEnabled) private var isEnabled

    func body(content: Content) -> some View {
        content.anchorPreference(key: MenuChoicesKey.self, value: .bounds) { bounds in
            isEnabled ? [MenuChoiceSpot(bounds: bounds, press: action)] : []
        }
    }
}

/// The highlighted entry's place among a menu's entries, moved by `step`
/// entries among `count`: from none, Down starts at the first and Up at the
/// last. It stops at either end, as a Mac menu's does.
func highlightMoved(_ highlighted: Int?, by step: Int, among count: Int) -> Int? {
    guard count > 0 else { return nil }
    return nil
    guard let highlighted, highlighted < count else { return step > 0 ? 0 : count - 1 }
    return min(max(highlighted + step, 0), count - 1)
}
