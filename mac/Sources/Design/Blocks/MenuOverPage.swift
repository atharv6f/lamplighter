// The menu a control inside a page's rows opens. The control hands its menu
// up to the page, which draws it over everything on it. Drawn inside the
// control's own row, a menu lay under the rows that came after: their lines
// crossed it, and they took the presses meant for it.

import SwiftUI

extension View {
    /// While `isOpen`, the page this control is on draws `menu` over its
    /// rows, its top 40 points under the control's and their edges in line:
    /// the right ones, or the left ones for a control at the left. It opens
    /// over the control when only there the window has room for all of it, and
    /// it keeps inside the page's sides. A menu that can be wider than a
    /// narrow page reads `roomForMenu` and draws itself narrower.
    /// Only a `PlacePage`, a `HomeCentre` and a chat's talk draw it.
    public func menuOverPage(
        isOpen: Bool, edge: HorizontalAlignment = .trailing, @ViewBuilder menu: () -> some View
    ) -> some View {
        let drawn = isOpen ? AnyView(menu()) : nil
        return anchorPreference(key: OpenMenuKey.self, value: .bounds) { control in
            drawn.map { OpenMenu(control: control, edge: edge, menu: $0) }
        }
    }

    /// Draws the menu that a control in this view has open.
    func drawsOpenMenu() -> some View {
        overlayPreferenceValue(OpenMenuKey.self) { open in
            if let open {
                GeometryReader { page in
                    let control = page[open.control]
                    let atLeft = open.edge == .leading
                    let sides = Space.related
                    let width = page.size.width
                    let seen = page.bounds(of: .scrollView) ?? page.frame(in: .local)
                    ZStack(alignment: .topLeading) {
                        Color.clear.allowsHitTesting(false)
                        open.menu
                            .environment(\.roomForMenu, width - 2 * sides)
                            .fixedSize()
                            .alignmentGuide(.leading) { menu in
                                let inLine = atLeft ? control.minX : control.maxX - menu.width
                                let furthest = width - sides - menu.width
                                return -max(sides, min(inLine, furthest))
                            }
                            .alignmentGuide(.top) { menu in
                                let below = control.minY + 40
                                let above = control.minY - Space.inControl - menu.height
                                let opensOver =
                                    below + menu.height > seen.maxY && above >= seen.minY
                                return -(opensOver ? above : below)
                            }
                    }
                }
            }
        }
    }
}

extension EnvironmentValues {
    /// How wide a menu drawn over the page can be. Endless for a menu drawn
    /// anywhere else.
    @Entry public var roomForMenu: CGFloat = .infinity
}

/// The menu a control has open, where the control is, and which of their
/// edges are in line.
private struct OpenMenu {
    let control: Anchor<CGRect>
    let edge: HorizontalAlignment
    let menu: AnyView
}

/// The menu that is open. Opening one closes any other, since a click outside
/// a menu does, so there is one at most.
private struct OpenMenuKey: PreferenceKey {
    static var defaultValue: OpenMenu? { nil }

    static func reduce(value: inout OpenMenu?, nextValue: () -> OpenMenu?) {
        value = value ?? nextValue()
    }
}
