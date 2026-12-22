// An image deep in a page opens over the whole page: the page around it
// gives it the way to say so. A press that reaches nothing looks the same as
// a broken button, so the way through is tried here on a real view.

import AppKit
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

/// What an image in the page last saw open.
@MainActor private final class Seen {
    var opened: OpenedImages?
}

/// Stands where an image of a message would, and opens at once.
private struct OpensAtOnce: View {
    let images: OpenedImages
    let seen: Seen
    @Environment(\.openedImages) private var openedImages

    var body: some View {
        Color.clear
            .task { openedImages?.wrappedValue = images }
            .onChange(of: openedImages?.wrappedValue) { _, now in seen.opened = now ?? nil }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImageInThePageOpensOverIt() async throws {
    let client = LinkClient(
        store: Store(), transport: PipeTransport(listeningOn: []),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)), log: LogList(),
        role: LinkRole(rawValue: "service"), appVersion: "0.0.1")
    let image = MessageImage(
        blob: BlobRef(id: "made-up", bytes: 1), mediaType: "image/png", width: 40, height: 30)
    let images = OpenedImages(images: [image, image], index: 1)
    let seen = Seen()
    let page = OpensAtOnce(images: images, seen: seen)
        .opensImages(from: ImageFiles(client: client))
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.titled],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: page.frame(width: 400, height: 300))
    window.orderFrontRegardless()
    var looks = 0
    while seen.opened == nil && looks < 40 {
        try await Task.sleep(for: .milliseconds(50))
        looks += 1
    }
    #expect(seen.opened == images)
    window.orderOut(nil)
}
