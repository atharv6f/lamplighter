// An artifact in the app's whole window: its card in the chat shows a picture
// of it and opens it, its page beside the chat is drawn from what the read
// gave, with the room the design gives it, and what was typed into it is still
// there when the window comes back.

import AppKit
import Core
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Screens

private let chatFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Chat.json")

/// The answer of the read of an artifact with one part.
private func answer(title: String = "Rent or buy") -> Json {
    let parts = #"""
        [{"id": "p-000000000001", "kind": "page", "parent": null, "name": "", "settings": {},
          "body": {"html": "<body bgcolor=#00aa55><h1 id=t>Rent or buy</h1><input id=price>"}}]
        """#
    return .object([
        "artifact": .object([
            "id": .string("a-00000000000a"), "type": .string("page"),
            "title": .string(title), "private": .bool(false), "outside": .bool(false),
            "version": .int(1),
        ]),
        "version": .int(1),
        "look": .object([
            "name": .string("Plain"), "page_color": .string("#ffffff"),
            "text_color": .string("#111111"), "quiet_color": .string("#777777"),
            "accent_color": .string("#3355cc"), "heading_font": .string("Avenir Next"),
            "text_font": .string("Georgia"), "heading_size": .int(22), "text_size": .int(12),
            "spacing": .string("normal"), "corners": .int(6),
        ]),
        "parts": .string(parts), "next_offset": .null, "rev": .string("1"),
        "at_pos": .int(1),
    ])
}

/// The page the card of that artifact has its picture of.
private func cardPage() throws -> String {
    guard case .object(let fields) = answer(), case .string(let parts)? = fields["parts"],
        case .string(let html)? = try JSONDecoder().decode(
            [ArtifactPart].self, from: Data(parts.utf8))[0].body["html"]
    else { throw CocoaError(.coderReadCorrupt) }
    return html
}

/// The records of the made-up chat, with the artifact saved by its first step.
private func withTheArtifactMade(_ records: Json?) throws -> Json {
    guard case .object(var fields)? = records,
        case .object(var chats)? = fields["timelines"],
        case .array(var items)? = chats["ses_made_up_1"],
        case .object(var step) = items[1]
    else { throw CocoaError(.fileReadCorruptFile) }
    step["label"] = .string("made_page")
    step["artifact"] = .string("a-00000000000a")
    items[1] = .object(step)
    chats["ses_made_up_1"] = .array(items)
    fields["timelines"] = .object(chats)
    return .object(fields)
}

/// The app's window at the made-up chat.
@MainActor private func windowShown(artifactOpen: Bool = true) throws -> NSWindow {
    window(of: try frameShown(artifactOpen: artifactOpen))
}

/// What the app shows at the made-up chat of the pictures, whose run made an
/// artifact, with the artifact open beside it or not.
@MainActor private func frameShown(
    artifactOpen: Bool, title: String = "Rent or buy"
) throws -> ShellFrame {
    let data = try Data(contentsOf: chatFixture)
    guard case .object(var fields) = try JSONDecoder().decode(Json.self, from: data),
        case .object(let route)? = fields["route"], case .object(var shown)? = route["chat"],
        case .object(var hello)? = fields["hello"],
        case .array(let offered)? = hello["capabilities"]
    else { throw CocoaError(.fileReadCorruptFile) }
    if artifactOpen {
        shown["artifact"] = .string("a-00000000000a")
        fields["route"] = .object(["artifact": .object(shown)])
    }
    fields["records"] = try withTheArtifactMade(fields["records"])
    hello["capabilities"] = .array(offered + [.string("artifacts")])
    fields["hello"] = .object(hello)
    let fixture = try JSONDecoder().decode(
        Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
    let frame = fixture.pictureFrame()
    frame.source.loader.holdAnswers([
        HeldAnswer(method: "artifact.get", params: [:], answer: .result(answer(title: title)))
    ])
    return frame
}

/// A window off every screen that shows the frame.
@MainActor private func window(of frame: ShellFrame) -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 1440, height: 900),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(
        rootView: ShellWindow.picture(of: frame).frame(width: 1440, height: 900))
    window.orderFrontRegardless()
    return window
}

@MainActor private func page(in view: NSView?) -> WalledWebView? {
    guard let view else { return nil }
    if let page = view as? WalledWebView { return page }
    return view.subviews.lazy.compactMap { page(in: $0) }.first
}

/// Where the made-up page's green is in the window, as a point of it from
/// the bottom left. Nothing else in the app has that color.
@MainActor private func greenPlace(in window: NSWindow) -> NSPoint? {
    guard let view = window.contentView,
        let cached = view.bitmapImageRepForCachingDisplay(in: view.bounds)
    else { return nil }
    view.cacheDisplay(in: view.bounds, to: cached)
    // The bitmap has the colors of this Mac's own screen, and `colorAt` doesn't say so.
    guard let drawn = cached.converting(to: .sRGB, renderingIntent: .default) else { return nil }
    let scale = CGFloat(drawn.pixelsWide) / view.bounds.width
    for y in stride(from: 0, to: drawn.pixelsHigh, by: 20) {
        for x in stride(from: 0, to: drawn.pixelsWide, by: 20) {
            if isGreen(drawn.colorAt(x: x, y: y)) {
                return NSPoint(
                    x: CGFloat(x) / scale, y: view.bounds.height - CGFloat(y) / scale)
            }
        }
    }
    return nil
}

private func isGreen(_ color: NSColor?) -> Bool {
    guard let color = color?.usingColorSpace(.sRGB) else { return false }
    return color.redComponent < 0.3 && color.greenComponent > 0.55 && color.blueComponent < 0.5
}

@MainActor private func click(_ place: NSPoint, in window: NSWindow) throws {
    for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        window.sendEvent(
            try #require(
                NSEvent.mouseEvent(
                    with: type, location: place, modifierFlags: [],
                    timestamp: ProcessInfo.processInfo.systemUptime,
                    windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                    clickCount: 1, pressure: 1)))
    }
}

@MainActor private func ask(_ page: WalledWebView?, _ script: String) async -> String? {
    try? await page?.callAsyncJavaScript(script, arguments: [:], contentWorld: .page) as? String
}

/// Looks again until it is so, for up to 20 seconds: a busy Mac takes long to
/// draw a page.
@MainActor private func comesTrue(
    in window: NSWindow, _ isSo: @MainActor () async -> Bool
) async throws -> Bool {
    for _ in 0..<200 {
        window.contentView?.layoutSubtreeIfNeeded()
        if await isSo() { return true }
        try await Task.sleep(for: .milliseconds(100))
    }
    return false
}

/// The least width the window can have at the made-up chat, once its artifact
/// is drawn.
@MainActor private func leastWidth(artifactOpen: Bool, title: String) async throws -> CGFloat {
    let frame = try frameShown(artifactOpen: artifactOpen, title: title)
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 720, height: 700),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    defer { window.close() }
    // Only a window whose content has no width of its own says what it needs.
    window.contentView = NSHostingView(rootView: ShellWindow.picture(of: frame))
    window.orderFrontRegardless()
    #expect(try await comesTrue(in: window) { greenPlace(in: window) != nil })
    // The window hears of the width it needs a little after it is drawn. On a
    // slow Mac it has heard of none by then, which reads as 0.
    #expect(try await comesTrue(in: window) { window.contentMinSize.width > 0 })
    for _ in 0..<20 {
        window.contentView?.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(20))
    }
    return window.contentMinSize.width
}

/// The last line of a card this wide, as it is drawn.
@MainActor private func caption(_ title: String, _ type: ArtifactType, width: CGFloat) -> Data? {
    let line = ArtifactCaption(title: title, type: ArtifactWords.type(type))
    return ImageRenderer(content: line.frame(width: width)).nsImage?.tiffRepresentation
}

@Suite(.serialized) @MainActor struct ArtifactPanelTests {
    @Test(.timeLimit(.minutes(2)), arguments: [true, false])
    func aLongTitleMakesTheWindowNoWider(artifactOpen: Bool) async throws {
        let short = try await leastWidth(artifactOpen: artifactOpen, title: "Rent")
        let long = try await leastWidth(
            artifactOpen: artifactOpen,
            title: String(repeating: "Lunch by the pond on the second Sunday. ", count: 5))
        #expect(long == short)
    }

    @Test func aNarrowCardShowsItsTitleAndAWideOneAlsoWhatItIs() throws {
        let narrow = try #require(caption("Lunch", .document, width: 94))
        #expect(narrow != caption("Rent", .document, width: 94))
        let long = String(repeating: "Lunch by the pond. ", count: 10)
        let wide = try #require(caption(long, .document, width: 300))
        #expect(wide != caption(long, .slides, width: 300))
    }

    @Test(.timeLimit(.minutes(2)))
    func aPageOpensBesideItsChatAndKeepsWhatWasTyped() async throws {
        let window = try windowShown()
        defer { window.close() }
        #expect(
            try await comesTrue(in: window) {
                await ask(page(in: window.contentView), "return t.textContent") == "Rent or buy"
            })
        let shown = try #require(page(in: window.contentView))
        // The window without its side menu and the chat beside the page.
        #expect(shown.frame.width > 600)
        #expect(shown.frame.height > 700)
        _ = await ask(shown, "price.value = '420'")

        let content = window.contentView
        window.contentView = NSView()
        try await Task.sleep(for: .milliseconds(500))
        window.contentView = content
        try await Task.sleep(for: .milliseconds(500))
        #expect(try await comesTrue(in: window) { page(in: content)?.window != nil })
        #expect(await ask(page(in: content), "return price.value") == "420")
    }

    @Test(.timeLimit(.minutes(2)))
    func theCardInTheChatShowsAPictureAndOpensTheArtifact() async throws {
        let pictured = try cardPage()
        let window = try windowShown(artifactOpen: false)
        defer { window.close() }
        #expect(
            try await comesTrue(in: window) { greenPlace(in: window) != nil },
            "the picture was taken: \(PagePictures.shared.has(pictured))")
        // The card has a picture. No page runs in the chat.
        #expect(page(in: window.contentView) == nil)
        try click(#require(greenPlace(in: window)), in: window)
        #expect(
            try await comesTrue(in: window) {
                await ask(page(in: window.contentView), "return t.textContent") == "Rent or buy"
            })
    }

    @Test(.timeLimit(.minutes(1))) func aPictureIsTheStartOfThePageMadeSmall() async throws {
        let picture = try #require(
            await PagePictures().picture(
                of: "<body style='margin:0'><p style='margin:0;height:390px;background:#00aa55'>"
                    + "<p style='margin:0;height:900px;background:#fff'>"))
        #expect(picture.size.width == PagePictures.size.width)
        #expect(abs(picture.size.height - PagePictures.size.height) < 1)
        let data = try #require(picture.tiffRepresentation)
        let drawn = try #require(NSBitmapImageRep(data: data))
        #expect(isGreen(drawn.colorAt(x: 4, y: 4)))
        #expect(isGreen(drawn.colorAt(x: drawn.pixelsWide - 4, y: drawn.pixelsHigh - 4)))
    }

    @Test(.timeLimit(.minutes(1))) func aPictureOfSlidesShowsTheWholeWidthOfOne() async throws {
        let picture = try #require(
            await PagePictures().picture(
                of: "<body style='margin:0'><div style='width:1900px;height:900px'></div>"
                    + "<div style='position:absolute;left:1800px;top:0;width:120px;height:900px;"
                    + "background:#00aa55'></div>",
                pageWidth: PagePictures.pageWidth(of: .slides)))
        let data = try #require(picture.tiffRepresentation)
        let drawn = try #require(NSBitmapImageRep(data: data))
        #expect(isGreen(drawn.colorAt(x: drawn.pixelsWide - 4, y: 4)))
        #expect(!isGreen(drawn.colorAt(x: drawn.pixelsWide / 2, y: 4)))
    }

    @Test(.timeLimit(.minutes(1))) func aPageRunsNoCodeForItsPicture() async throws {
        let picture = try #require(
            await PagePictures().picture(
                of: "<body bgcolor=#00aa55><script>document.body.bgColor = 'white'</script>"))
        let data = try #require(picture.tiffRepresentation)
        #expect(isGreen(try #require(NSBitmapImageRep(data: data)).colorAt(x: 4, y: 4)))
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatTakesTooLongHasNoPicture() async {
        let pictures = PagePictures(timeLimits: [.zero, .zero])
        #expect(await pictures.picture(of: "<p>Rent or buy") == nil)
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatRanOutOfTimeIsTriedOnceMore() async {
        let pictures = PagePictures(timeLimits: [.zero, .seconds(30)])
        #expect(await pictures.picture(of: "<p>Rent or buy") != nil)
    }

    /// A bar the page gives a look of its own is there on every Mac, also on
    /// one that shows its own bars only while something scrolls.
    @Test(.timeLimit(.minutes(1))) func aPictureShowsNoScrollBar() async throws {
        let picture = try #require(
            await PagePictures().picture(
                of: "<style>::-webkit-scrollbar{width:60px;background:#fff}</style>"
                    + "<body style='margin:0'><p style='margin:0;height:900px;background:#00aa55'>"
            ))
        let data = try #require(picture.tiffRepresentation)
        let drawn = try #require(NSBitmapImageRep(data: data))
        #expect(isGreen(drawn.colorAt(x: drawn.pixelsWide - 4, y: 4)))
    }

    @Test(.timeLimit(.minutes(1))) func aCardThatIsGoneHasNoPictureTaken() async {
        let pictures = PagePictures()
        let gone = Task { _ = await pictures.picture(of: "<p>Rent or buy") }
        gone.cancel()
        await gone.value
        #expect(!pictures.has("<p>Rent or buy"))
        #expect(await pictures.picture(of: "<p>Rent or buy") != nil)
        #expect(pictures.has("<p>Rent or buy"))
    }

    @Test(.timeLimit(.minutes(2)))
    func whatACommentChangedIsMarkedInThePage() async throws {
        let commented = chatFixture.deletingLastPathComponent()
            .appendingPathComponent("Chat.commented.json")
        let window = window(of: try Fixture(contentsOf: commented).pictureFrame())
        defer { window.close() }
        #expect(
            try await comesTrue(in: window) {
                await ask(
                    page(in: window.contentView),
                    "return document.querySelector('[data-lamplighter]')?.textContent ?? ''"
                )?.hasPrefix("What to ask") == true
            })
    }

    @Test(.timeLimit(.minutes(2)))
    func anEarlierVersionStandsInThePlaceOfTheNewest() async throws {
        let earlier = chatFixture.deletingLastPathComponent()
            .appendingPathComponent("Chat.earlierArtifact.json")
        let window = window(of: try Fixture(contentsOf: earlier).pictureFrame())
        defer { window.close() }
        let questions = "return document.querySelector('li')?.textContent"
        #expect(
            try await comesTrue(in: window) {
                await ask(page(in: window.contentView), questions) == "When the lift is repaired"
            })
    }

    @Test(.timeLimit(.minutes(1))) func theSameTextIsNotLoadedAnew() async throws {
        let page = WalledPage()
        await page.open("<p>Rent or buy")
        let first = try #require(page.view)
        await page.open("<p>Rent or buy")
        #expect(page.view === first)
        await page.open("<p>Buy")
        #expect(page.view !== first)
        #expect(page.view != nil)
    }

    @Test(.timeLimit(.minutes(1))) func aMadePageStaysOnLightPaperInTheDarkLook() async throws {
        let app = NSApplication.shared
        let before = app.appearance
        defer { app.appearance = before }
        app.appearance = NSAppearance(named: .darkAqua)
        let page = WalledPage()
        await page.open("<p>Rent or buy")
        let view = try #require(page.view)
        #expect(view.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .aqua)
    }
}
