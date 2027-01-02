// The lamp that says how the service is, wherever the app draws it: beside
// the app's name, over a greeting, at the foot of the menu bar's panel, and in
// the menu bar itself (MenuBarLamp.swift). It is the street lamp of the app's icon with two panes
// of glass, and what it says is in their shape, never in the colour alone.

import AppKit
import SwiftUI

/// How the lamp is drawn.
public enum LampLook: Sendable, CaseIterable {
    /// Both panes lit.
    case running
    /// Both panes lit, with a dot beside the roof.
    case needsYou
    /// One pane lit.
    case paused
    /// Neither pane lit.
    case notRunning
}

/// How tall the lamp is drawn, in points.
public enum LampSize: CGFloat, Sendable, CaseIterable {
    /// Beside the line at the foot of the menu bar's panel.
    case foot = 15
    /// Beside the app's name.
    case name = 20
    /// Over a greeting.
    case greeting = 36
}

/// The lamp in the app's colours. The words beside it say the same, so the
/// accessibility tree leaves it out.
public struct LampMark: View {
    let look: LampLook
    let size: LampSize

    /// The lamp, and how tall it is.
    public init(_ look: LampLook, size: LampSize) {
        self.look = look
        self.size = size
    }

    /// The lamp, and the dot when something needs the owner. A lamp that is
    /// out is grey.
    public var body: some View {
        LampDrawing(
            look: look, side: size.rawValue,
            metal: look == .notRunning ? Palette.ink3 : Palette.teal, glass: Palette.light
        )
        .overlay {
            if look == .needsYou {
                let dot = LampDot.place(in: size.rawValue)
                Circle().fill(Palette.amber)
                    .frame(width: dot.width, height: dot.height)
                    .position(x: dot.midX, y: dot.midY)
            }
        }
        .accessibilityHidden(true)
    }
}

/// Where the dot stands: in a square of 18 points, on the right of the roof.
enum LampDot {
    /// The dot's place in a lamp of this size, measured from the top left.
    static func place(in side: CGFloat) -> CGRect {
        let point = side / 18
        return CGRect(x: 13.3 * point, y: 0.2 * point, width: 4.6 * point, height: 4.6 * point)
    }
}

/// The lamp's parts, each in its colour.
struct LampDrawing: View {
    let look: LampLook
    let side: CGFloat
    let metal: Color
    let glass: Color

    var body: some View {
        ZStack {
            OwnDrawing("lamp-frame", side: side).foregroundStyle(metal)
            pane(isLit: look != .notRunning)
            // The right pane is the left one, mirrored.
            pane(isLit: look == .running || look == .needsYou).scaleEffect(x: -1)
        }
        .frame(width: side, height: side)
    }

    /// The left pane: full of light, or only its edge.
    private func pane(isLit: Bool) -> some View {
        OwnDrawing(isLit ? "lamp-pane-lit" : "lamp-pane-out", side: side)
            .foregroundStyle(isLit ? glass : metal)
    }
}
