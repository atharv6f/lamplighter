// The lamp in the Mac's menu bar: a picture in one colour, which the bar draws
// in its own ink, and the dot that stands on it while something needs the
// owner.

import AppKit
import SwiftUI

/// The lamp as the menu bar's picture.
public enum MenuBarLamp {
    /// How wide and tall the picture is, in points.
    static let side: CGFloat = 18

    /// The lamp without its dot, as a template: the menu bar draws it in its
    /// own ink, light or dark, which a dot in a colour of its own would end.
    @MainActor public static func picture(of look: LampLook, scale: CGFloat) -> NSImage? {
        let renderer = ImageRenderer(
            content: LampDrawing(look: look, side: side, metal: .black, glass: .black))
        renderer.scale = scale
        let picture = renderer.nsImage
        picture?.isTemplate = true
        return picture
    }
}

/// The amber dot beside the lamp while something needs the owner. It is a view
/// over the button, so the lamp under it stays in the menu bar's own ink.
public final class MenuBarDot: NSView {
    /// Puts the dot by the roof of the lamp in the middle of this button.
    public func stand(on button: NSView) {
        let place = LampDot.place(in: MenuBarLamp.side)
        translatesAutoresizingMaskIntoConstraints = false
        button.addSubview(self)
        NSLayoutConstraint.activate([
            widthAnchor.constraint(equalToConstant: place.width),
            heightAnchor.constraint(equalToConstant: place.height),
            centerXAnchor.constraint(
                equalTo: button.centerXAnchor, constant: place.midX - MenuBarLamp.side / 2),
            centerYAnchor.constraint(
                equalTo: button.centerYAnchor, constant: place.midY - MenuBarLamp.side / 2),
        ])
    }

    /// The dot, in its one colour.
    override public func draw(_ dirtyRect: NSRect) {
        Palette.forAppKit(Palette.menuBarDot).setFill()
        NSBezierPath(ovalIn: bounds).fill()
    }

    /// Never: a click on the dot is a click on the lamp.
    override public func hitTest(_ point: NSPoint) -> NSView? { nil }
}
