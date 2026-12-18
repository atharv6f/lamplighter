// The menu bar's panel is the canvas's width, and as tall as what it holds
// up to the canvas's height, so a panel with little in it shows no tall
// empty gap.

import AppKit
import SwiftUI
import Testing

@testable import Screens

@MainActor private func panelSize(holding height: CGFloat) -> NSSize {
    let controller = PanelHost.controller(for: Color.clear.frame(height: height))
    controller.view.layoutSubtreeIfNeeded()
    return controller.preferredContentSize
}

@MainActor @Test func thePanelIsAsTallAsWhatItHolds() {
    #expect(panelSize(holding: 200) == NSSize(width: 360, height: 200))
}

@MainActor @Test func thePanelGrowsNoTallerThanTheCanvasDrawsIt() {
    #expect(panelSize(holding: 900) == NSSize(width: 360, height: 540))
}
