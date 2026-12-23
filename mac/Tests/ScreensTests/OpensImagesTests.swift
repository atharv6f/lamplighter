// An image deep in a page opens over the whole page: the page around it
// gives it the way to say so. A press that reaches nothing looks the same as
// a broken button, so the way through is tried here on a real view. The open
// image has the keyboard, and gives it back to the message the owner was
// typing.

import AppKit
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Design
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
    // Far off every screen, and with no title bar: AppKit moves a window that
    // has one onto the screen, in front of whoever is working on this Mac.
    let window = NSWindow(
        contentRect: NSRect(x: -5000, y: -5000, width: 400, height: 300), styleMask: [.borderless],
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

/// Whether the page shows an open image.
@MainActor @Observable private final class Viewing {
    var isOpen = false
}

/// A page with a composer, and an image that opens over it.
private struct PageWithComposer: View {
    @Bindable var viewing: Viewing
    let images: OpenedImages
    let files: ImageFiles

    var body: some View {
        Composer(
            "Message", prompt: "Made up", text: .constant("Made-up words"), onReturn: {},
            controls: { EmptyView() }, send: { EmptyView() }
        )
        .composerTakesTheKeyboard()
        .overlay {
            if viewing.isOpen {
                ImageViewer(
                    opened: images, files: files, show: { _ in },
                    close: { viewing.isOpen = false })
            }
        }
        .frame(width: 400, height: 300)
    }
}

@MainActor @Test(.timeLimit(.minutes(2)))
func anOpenImageHasTheComposersKeyboardUntilItCloses() async throws {
    let client = LinkClient(
        store: Store(), transport: PipeTransport(listeningOn: []),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)), log: LogList(),
        role: LinkRole(rawValue: "service"), appVersion: "0.0.1")
    let image = MessageImage(
        blob: BlobRef(id: "made-up", bytes: 1), mediaType: "image/png", width: 40, height: 30)
    let viewing = Viewing()
    let window = NSWindow(
        contentRect: NSRect(x: -5000, y: -5000, width: 400, height: 300), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(
        rootView: PageWithComposer(
            viewing: viewing, images: OpenedImages(images: [image], index: 0),
            files: ImageFiles(client: client)))
    window.orderFrontRegardless()
    defer { window.orderOut(nil) }
    // A busy Mac, running every test at once, may take many seconds to draw.
    func composer(hasTheKeyboard expected: Bool) async throws -> Bool {
        let end = ContinuousClock.now + .seconds(30)
        while (window.firstResponder is PlainTextView) != expected {
            guard ContinuousClock.now < end else { return false }
            window.contentView?.layoutSubtreeIfNeeded()
            try await Task.sleep(for: .milliseconds(20))
        }
        return true
    }
    #expect(try await composer(hasTheKeyboard: true))
    viewing.isOpen = true
    #expect(try await composer(hasTheKeyboard: false))
    viewing.isOpen = false
    #expect(try await composer(hasTheKeyboard: true))
}
