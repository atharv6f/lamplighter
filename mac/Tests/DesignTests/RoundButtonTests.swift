// Which way of drawing a round button takes a press off its middle.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor private final class Presses {
    var count = 0
}

private struct Bare: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View { configuration.label }
}

private struct Overlaid: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.overlay(Circle().fill(Color.black.opacity(0)).allowsHitTesting(false))
    }
}

private struct Hovered: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.onHover { _ in }
    }
}

private struct Shaped: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .overlay(Circle().fill(Color.black.opacity(0)).allowsHitTesting(false))
            .onHover { _ in }.contentShape(Circle())
    }
}

@MainActor private func label(_ shape: Bool = true) -> some View {
    IconView(.stop, size: .size14).frame(width: 34, height: 34).contentShape(Circle())
}

@MainActor private func variants(_ press: @escaping () -> Void) -> [(String, AnyView)] {
    [
        ("stop", AnyView(SendButton(.stop, "Stop", tip: "Made up", action: press))),
        ("to end", AnyView(ToEndButton("End", action: press))),
        ("plain", AnyView(Button(action: press) { label() }.buttonStyle(.plain))),
        ("bare", AnyView(Button(action: press) { label() }.buttonStyle(Bare()))),
        ("overlaid", AnyView(Button(action: press) { label() }.buttonStyle(Overlaid()))),
        ("hovered", AnyView(Button(action: press) { label() }.buttonStyle(Hovered()))),
        ("shaped", AnyView(Button(action: press) { label() }.buttonStyle(Shaped()))),
        (
            "press style",
            AnyView(Button(action: press) { label() }.buttonStyle(.press(.mark(radius: 17))))
        ),
        (
            "press, shaped after",
            AnyView(
                Button(action: press) { label() }.buttonStyle(.press(.mark(radius: 17)))
                    .contentShape(Circle()))
        ),
        ("bare, help", AnyView(Button(action: press) { label() }.buttonStyle(Bare()).help("a"))),
        (
            "bare, round behind",
            AnyView(
                Button(action: press) { label() }.buttonStyle(Bare())
                    .background(Circle().fill(Color.black)))
        ),
        (
            "bare, square shape",
            AnyView(
                Button(action: press) {
                    IconView(.stop, size: .size14).frame(width: 34, height: 34)
                        .contentShape(Rectangle())
                }.buttonStyle(Bare()))
        ),
        (
            "bare, round in the label",
            AnyView(
                Button(action: press) {
                    IconView(.stop, size: .size14).frame(width: 34, height: 34)
                        .background(Circle().fill(Color.black))
                }.buttonStyle(Bare()))
        ),
        (
            "tap gesture",
            AnyView(label().onTapGesture(perform: press))
        ),
    ]
}

/// The presses a window's middle and points beside it take, one digit each.
@MainActor private func taken(
    _ index: Int, side: CGFloat, wait: Int, make: Bool, origin: CGFloat
) async throws -> (String, String) {
    let taken = Presses()
    let (name, view) = variants { taken.count += 1 }[index]
    let window = NSWindow(
        contentRect: CGRect(x: origin, y: origin, width: side, height: side),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    let host = NSHostingView(rootView: view.frame(width: side, height: side))
    window.contentView = host
    host.layoutSubtreeIfNeeded()
    window.orderFrontRegardless()
    defer { window.orderOut(nil) }
    if make { try await Task.sleep(for: .milliseconds(300)) }
    var found = ""
    for x in [0, 5, 8, 11, 14, 16, 20] as [CGFloat] {
        taken.count = 0
        let place = CGPoint(x: side / 2 + x, y: side / 2)
        for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
            let event = try #require(
                NSEvent.mouseEvent(
                    with: kind, location: place, modifierFlags: [],
                    timestamp: ProcessInfo.processInfo.systemUptime,
                    windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                    clickCount: 1, pressure: kind == .leftMouseDown ? 1 : 0))
            window.sendEvent(event)
            try await Task.sleep(for: .milliseconds(wait))
        }
        found += "\(taken.count)"
    }
    return (name, found)
}

@MainActor @Test func theProbe() async throws {
    print("PROBE", ProcessInfo.processInfo.operatingSystemVersionString)
    let ways: [(String, CGFloat, Int, Bool, CGFloat)] = [
        ("as the test", 60, 20, false, -5000), ("after a wait", 60, 20, true, -5000),
        ("slow press", 60, 150, true, -5000), ("large window", 300, 60, true, -5000),
        ("on the screen", 300, 60, true, 100),
    ]
    for (way, side, wait, make, origin) in ways {
        for index in variants({}).indices {
            let (name, found) = try await taken(
                index, side: side, wait: wait, make: make, origin: origin)
            print("PROBE \(way) | \(name) | \(found)")
        }
    }
}
