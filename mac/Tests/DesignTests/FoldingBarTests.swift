// The bar over something open keeps every button in sight, however narrow
// its place is.

import SwiftUI
import Testing

@testable import Design

/// Where each part of the bar stands in it.
@MainActor private final class Places {
    var title: CGRect = .zero
    var buttons: CGRect = .zero
    var last: CGRect = .zero
}

@MainActor private func bar(_ places: Places, leastTitle: CGFloat = 40) -> some View {
    FoldingBar {
        Color.clear.frame(minWidth: leastTitle, idealWidth: 300, maxWidth: .infinity)
            .frame(height: 20)
            .onGeometryChange(for: CGRect.self) {
                $0.frame(in: .named("bar"))
            } action: {
                places.title = $0
            }
        Color.clear.frame(width: 350, height: 28)
            .onGeometryChange(for: CGRect.self) {
                $0.frame(in: .named("bar"))
            } action: {
                places.buttons = $0
            }
        Color.clear.frame(width: 30, height: 30)
            .onGeometryChange(for: CGRect.self) {
                $0.frame(in: .named("bar"))
            } action: {
                places.last = $0
            }
    }
    .coordinateSpace(.named("bar"))
}

@MainActor private func places(in width: CGFloat, leastTitle: CGFloat = 40) -> Places {
    let places = Places()
    let host = NSHostingView(rootView: bar(places, leastTitle: leastTitle).frame(width: width))
    host.frame = CGRect(x: 0, y: 0, width: width, height: 200)
    host.layoutSubtreeIfNeeded()
    return places
}

@MainActor @Test func aWideBarIsOneLine() {
    let places = places(in: 800)
    #expect(places.last.maxX == 800)
    #expect(places.buttons.maxX == places.last.minX - Space.inCard)
    #expect(places.title.maxX == places.buttons.minX - Space.inCard)
    #expect(places.buttons.midY == places.last.midY)
}

@MainActor @Test func theButtonsOfANarrowBarStandUnderItsTitle() {
    let places = places(in: 420)
    #expect(places.last.maxX == 420)
    #expect(places.title.maxX == places.last.minX - Space.inCard)
    #expect(places.buttons.maxX == 420)
    #expect(places.buttons.minX >= 0)
    #expect(places.buttons.minY >= places.last.maxY)
}

/// What stands by the title and can't shrink leaves it its letters.
@MainActor @Test func theButtonsGiveWayToATitleWithAButtonOfItsOwn() {
    let places = places(in: 600, leastTitle: 150)
    #expect(places.buttons.minY >= places.last.maxY)
    #expect(places.title.width > 500)
}

@MainActor @Test func aBarIsNoNarrowerThanItsButtons() {
    let host = NSHostingController(rootView: bar(Places()))
    #expect(host.sizeThatFits(in: CGSize(width: 0, height: 200)).width == 350)
}
