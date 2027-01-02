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
    /// it keeps inside the page's sides. One with room on neither side goes up
    /// over its control, as far as its foot needs. A menu that can be wider than
    /// a narrow page reads `roomForMenu` and draws itself narrower, and one with
    /// a list in it reads `heightForMenu` and scrolls the list sooner.
    /// Only a `PlacePage`, a `HomeCentre`, a chat's page and an artifact beside
    /// it draw it.
    public func menuOverPage(
        isOpen: Bool, edge: HorizontalAlignment = .trailing, @ViewBuilder menu: () -> some View
    ) -> some View {
        let drawn = isOpen ? AnyView(menu()) : nil
        return anchorPreference(key: OpenMenuKey.self, value: .bounds) { control in
            drawn.map { OpenMenu(control: control, edge: edge, menu: $0) }
        }
    }

    /// Draws the menu that a control in this view has open. Inside a scroll
    /// view the menu keeps to what shows of it, and elsewhere to this view.
    public func drawsOpenMenu() -> some View {
        drawsOpenMenu { $0.bounds(of: .scrollView) ?? $0.frame(in: .local) }
    }

    /// Draws the menu that a control in the foot of a page has open. A foot can
    /// be lower than the menu, which then goes up over the page.
    func drawsOpenMenuOfAFoot() -> some View {
        drawsOpenMenu { foot in
            let inWindow = foot.frame(in: .global)
            return CGRect(
                x: 0, y: -inWindow.minY, width: inWindow.width, height: inWindow.maxY)
        }
    }

    /// Draws the open menu inside `room`, which is measured in this view.
    private func drawsOpenMenu(
        in room: @escaping (GeometryProxy) -> CGRect
    ) -> some View {
        overlayPreferenceValue(OpenMenuKey.self) { open in
            if let open {
                GeometryReader { page in
                    let control = page[open.control]
                    let atLeft = open.edge == .leading
                    let sides = Space.related
                    let width = page.size.width
                    let seen = room(page)
                    ZStack(alignment: .topLeading) {
                        Color.clear.allowsHitTesting(false)
                        open.menu
                            .environment(\.roomForMenu, width - 2 * sides)
                            .environment(
                                \.heightForMenu, heightForMenu(under: control.minY, in: seen)
                            )
                            .fixedSize()
                            .alignmentGuide(.leading) { menu in
                                let inLine = atLeft ? control.minX : control.maxX - menu.width
                                let furthest = width - sides - menu.width
                                return -max(sides, min(inLine, furthest))
                            }
                            .alignmentGuide(.top) { menu in
                                -menuTop(under: control.minY, tall: menu.height, in: seen)
                            }
                    }
                }
            }
        }
    }
}

/// How far under its control's top a menu opens.
private let menuDrop: CGFloat = 40

/// Where the top of a menu this tall stands, for a control whose top is at
/// `top` and a page of which `seen` is on screen.
func menuTop(under top: CGFloat, tall: CGFloat, in seen: CGRect) -> CGFloat {
    let below = top + menuDrop
    let above = top - Space.inControl - tall
    if below + tall <= seen.maxY { return below }
    if above >= seen.minY { return above }
    return max(seen.minY, min(below, seen.maxY - Space.related - tall))
}

/// The most a menu can be tall and still open under its control.
func heightForMenu(under top: CGFloat, in seen: CGRect) -> CGFloat {
    seen.maxY - Space.related - top - menuDrop
}

extension EnvironmentValues {
    /// How wide a menu drawn over the page can be. Endless for a menu drawn
    /// anywhere else.
    @Entry public var roomForMenu: CGFloat = .infinity
    /// How tall a menu drawn over the page can be and still open under its
    /// control. Endless for a menu drawn anywhere else.
    @Entry public var heightForMenu: CGFloat = .infinity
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
