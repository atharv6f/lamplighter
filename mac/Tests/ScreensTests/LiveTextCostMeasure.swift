// How long one more piece of a reply being written takes to draw, by the
// reply's length. A throwaway measure.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

@MainActor @Observable private final class Growing {
    var text = MarkedText(text: "", source: .model, unseen: [], cut: false)
}

private struct GrowingPage: View {
    let growing: Growing
    var body: some View {
        ScrollView {
            VStack(alignment: .leading) {
                MarkedTextView(
                    reply: growing.text, blocks: formattedReply(growing.text),
                    roles: ReplyRoles.chatReply, outsideLabel: "")
            }
            .frame(width: 680)
        }
        .defaultScrollAnchor(.bottom)
        .frame(width: 800, height: 700)
    }
}

/// A made-up essay: a heading every fifth paragraph, about 480 characters each.
private func essay(_ characters: Int) -> String {
    let line =
        "A lighthouse stands where the land ends, and its keeper trims the lamp at dusk, writes the "
        + "weather in the log, and listens for the horn. Made up for this measure, it says little. "
    var text = ""
    var number = 0
    while text.count < characters {
        number += 1
        if number % 5 == 1 { text += "## Part \(number / 5 + 1)\n\n" }
        text += line + line + "Paragraph \(number) ends **here**.\n\n"
    }
    return String(text.prefix(characters))
}

@MainActor @Test func howLongOnePieceTakes() async throws {
    let growing = Growing()
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 800, height: 700), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    let host = NSHostingView(rootView: GrowingPage(growing: growing))
    window.contentView = host
    let bitmap = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
    let clock = ContinuousClock()
    for size in [1_000, 3_000, 6_000, 12_000, 25_000, 50_000] {
        let whole = essay(size + 400)
        func text(_ step: Int) -> MarkedText {
            MarkedText(
                text: String(whole.prefix(size + step * 5)), source: .model, unseen: [],
                cut: false)
        }
        growing.text = text(0)
        host.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(300))
        var laidOut: [Duration] = []
        var drawn: [Duration] = []
        for step in 1...30 {
            let next = text(step)
            laidOut.append(
                clock.measure {
                    growing.text = next
                    host.layoutSubtreeIfNeeded()
                })
            drawn.append(clock.measure { host.cacheDisplay(in: host.bounds, to: bitmap) })
            await Task.yield()
        }
        let parse = clock.measure { for step in 1...10 { _ = formattedReply(text(step)) } } / 10
        let view = SelectableTextView(usingTextLayoutManager: false)
        view.setUpAsSelectableText()
        let shown = try #require(formattedReply(text(1)))
        var made: ShownText?
        let build = clock.measure {
            made = ShownText(run: shown, roles: .chatReply, ground: .light)
        }
        view.textStorage?.setAttributedString(try #require(made).drawn)
        let measure = clock.measure { _ = view.size(within: 680) }
        print(
            "LIVETEXT size=\(size) layout_median=\(laidOut.sorted()[15]) "
                + "layout_worst=\(laidOut.max()!) draw_median=\(drawn.sorted()[15]) "
                + "parse=\(parse) build=\(build) measure_once=\(measure)")
    }
}
